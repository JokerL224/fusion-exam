# -*- coding: utf-8 -*-
"""融合教育培训答题系统原型 —— FastAPI 后端入口。"""
import os, csv, io, json, uuid
from fastapi import FastAPI, Header, HTTPException, Depends
from fastapi.responses import HTMLResponse, StreamingResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional, List

from database import init_db, get_conn, ROLES, now_str, execute, insert_id, scalar, IntegrityError

BASE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(BASE, "static")

app = FastAPI(title="融合教育培训答题系统原型")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)
init_db()

# 内存登录态（原型；上线应改用服务端会话/JWT 并持久化）
TOKENS = {}


# ---------- 鉴权 ----------
def require_admin(authorization: Optional[str] = Header(None)):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="未登录")
    token = authorization.split(" ", 1)[1]
    if token not in TOKENS:
        raise HTTPException(status_code=401, detail="登录已失效，请重新登录")
    return TOKENS[token]


class LoginBody(BaseModel):
    username: str
    password: str


class QuestionBody(BaseModel):
    role: str
    type: str
    dim: str
    level: str
    stem: str
    answer: str
    sub: Optional[str] = None
    options: Optional[List[str]] = None


class SubmitAnswer(BaseModel):
    question_id: int
    chosen: str


class SubmitBody(BaseModel):
    role: str
    school: str
    duration_sec: int
    answers: List[SubmitAnswer]


def parse_answer(raw):
    try:
        return json.loads(raw)
    except Exception:
        return raw


def row_to_q(r, with_answer=False):
    q = {
        "id": r["id"], "role": r["role"], "type": r["type"], "dim": r["dim"],
        "sub": r["sub"], "level": r["level"], "stem": r["stem"],
        "options": json.loads(r["options"]) if r["options"] else None,
    }
    if with_answer:
        q["answer"] = parse_answer(r["answer"])
    return q


def _judge_is_true(raw):
    v = parse_answer(raw)
    if isinstance(v, bool):
        return v
    return str(v).strip().lower() == "true"


def _interleave_judge(jrows):
    """判断题按对错尽量交替排列；不改变每题答案，仅把错题均匀插入整段。"""
    true = [r for r in jrows if _judge_is_true(r["answer"])]
    false = [r for r in jrows if not _judge_is_true(r["answer"])]
    n = len(true) + len(false)
    fpos = set()
    if false:
        for i in range(len(false)):
            fpos.add(round((i + 1) * n / (len(false) + 1)) - 1)
    res, ti, fi = [], 0, 0
    for p in range(n):
        if p in fpos and fi < len(false):
            res.append(false[fi]); fi += 1
        else:
            res.append(true[ti]); ti += 1
    return res


# ---------- 前台 ----------
@app.get("/api/meta")
def meta():
    conn = get_conn()
    schools = [dict(s) for s in execute(conn, "SELECT id, name, stage FROM school ORDER BY stage, name")]
    conn.close()
    return {"roles": ROLES, "schools": schools}


@app.get("/api/questions")
def questions(role: str):
    conn = get_conn()
    rows = execute(conn,
        "SELECT * FROM question WHERE role=? ORDER BY id", (role,)
    ).fetchall()
    conn.close()
    choices = [r for r in rows if r["type"] == "choice"]
    judges = _interleave_judge([r for r in rows if r["type"] == "judge"])
    ordered = choices + judges
    return [row_to_q(r, with_answer=False) for r in ordered]


@app.post("/api/submit")
def submit(body: SubmitBody):
    if body.role not in ROLES:
        raise HTTPException(status_code=400, detail="身份无效")
    conn = get_conn()
    rows = execute(conn, "SELECT * FROM question WHERE role=?", (body.role,)).fetchall()
    bank = {r["id"]: r for r in rows}
    if not bank:
        raise HTTPException(status_code=404, detail="该身份暂无题库")

    dim_scores = {}
    answers_out = []
    score = 0
    total = len(bank)
    # 按全部题库初始化各知识点题数；未作答的题同样计入总数，使反馈与真实作答一一对应
    for q in bank.values():
        dim_scores.setdefault(q["dim"], {"correct": 0, "total": 0})
        dim_scores[q["dim"]]["total"] += 1
    for ans in body.answers:
        q = bank.get(ans.question_id)
        if not q:
            continue
        correct_ans = parse_answer(q["answer"])
        chosen = ans.chosen
        if isinstance(correct_ans, bool):
            is_ok = str(chosen).lower() == str(correct_ans).lower()
        else:
            is_ok = str(chosen).upper() == str(correct_ans).upper()
        if is_ok:
            score += 1
        d = q["dim"]
        if is_ok:
            dim_scores[d]["correct"] += 1
        answers_out.append((q["id"], chosen, 1 if is_ok else 0, d))

    record_id = insert_id(conn,
        "INSERT INTO exam_record (role, school, duration_sec, score, total, dim_scores, created_at) VALUES (?,?,?,?,?,?,?)",
        (body.role, body.school, body.duration_sec, score, total,
         json.dumps(dim_scores, ensure_ascii=False), now_str()))
    for qid, chosen, is_ok, d in answers_out:
        execute(conn,
            "INSERT INTO exam_answer (record_id, question_id, chosen, correct, dim) VALUES (?,?,?,?,?)",
            (record_id, qid, chosen, is_ok, d))
    conn.commit()

    # 知识点字典（名称 + 建议）
    dim_rows = execute(conn, "SELECT code, name, advice FROM dim_map").fetchall()
    dim_map = {d["code"]: {"name": d["name"], "advice": d["advice"]} for d in dim_rows}

    dim_report = []
    weak = []
    for d, st in dim_scores.items():
        rate = round(st["correct"] / st["total"] * 100) if st["total"] else 0
        info = dim_map.get(d, {"name": d, "advice": ""})
        item = {"dim": d, "name": info["name"], "correct": st["correct"],
                "total": st["total"], "rate": rate, "advice": info["advice"]}
        dim_report.append(item)
        if rate < 60:
            weak.append(item)
    conn.close()

    return {
        "record_id": record_id,
        "score": score, "total": total,
        "accuracy": round(score / total * 100) if total else 0,
        "duration_sec": body.duration_sec,
        "dim_report": sorted(dim_report, key=lambda x: x["rate"]),
        "weak": weak,
    }


class ReportDim(BaseModel):
    name: str
    correct: int
    total: int
    rate: int


class ReportWeak(BaseModel):
    name: str
    correct: int
    total: int
    rate: int
    note: str


class ReportAdvice(BaseModel):
    name: str
    advice: str


class ReportBody(BaseModel):
    role: str
    school: str
    roleLabel: str
    accuracy: int
    score: int
    total: int
    done: int
    duration: str
    summary1: str
    grade_label: str
    grade_comment: str
    summary2: str
    dims: List[ReportDim]
    weak: List[ReportWeak]
    weak_head: str
    opening: str
    weak_advice: List[ReportAdvice]
    good_tips: List[str]


@app.post("/api/export-report")
def export_report(body: ReportBody):
    from docx import Document
    doc = Document()
    doc.add_heading("融合教育培训答题反馈报告", level=1)

    doc.add_paragraph(f"身份：{body.roleLabel}　　学校：{body.school}")
    doc.add_paragraph(f"得分 {body.score}/{body.total}　作答 {body.done}/{body.total}　"
                      f"正确率 {body.accuracy}%　用时 {body.duration}")

    doc.add_heading("一、答题情况", level=2)
    doc.add_paragraph(body.summary1)

    doc.add_heading("二、学习效果分析", level=2)
    p = doc.add_paragraph(); r = p.add_run(f"评定等级：{body.grade_label}"); r.bold = True
    doc.add_paragraph(body.grade_comment)
    doc.add_paragraph(body.summary2)
    t = doc.add_table(rows=1, cols=3); t.style = "Table Grid"
    for i, h in enumerate(["知识点", "答对/总数", "正确率(%)"]):
        t.rows[0].cells[i].text = h
    for d in body.dims:
        c = t.add_row().cells
        c[0].text = d.name; c[1].text = f"{d.correct}/{d.total}"; c[2].text = str(d.rate)

    doc.add_heading("三、存在薄弱的地方", level=2)
    doc.add_paragraph(body.weak_head)
    for w in body.weak:
        p = doc.add_paragraph(); r = p.add_run(f"{w.name}（{w.rate}%）"); r.bold = True
        doc.add_paragraph(w.note)

    doc.add_heading("四、后续工作改进建议", level=2)
    doc.add_paragraph(body.opening)
    for a in body.weak_advice:
        p = doc.add_paragraph(); r = p.add_run(a.name); r.bold = True
        doc.add_paragraph(a.advice)
    for g in body.good_tips:
        doc.add_paragraph(g)

    buf = io.BytesIO(); doc.save(buf); buf.seek(0)
    return StreamingResponse(buf,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": "attachment; filename=feedback_report.docx"})


# ---------- 后台 ----------
@app.post("/api/admin/login")
def login(body: LoginBody):
    conn = get_conn()
    r = execute(conn, "SELECT * FROM admin WHERE username=?", (body.username,)).fetchone()
    conn.close()
    from database import hash_pwd
    if not r or r["password_hash"] != hash_pwd(body.password):
        raise HTTPException(status_code=401, detail="账号或密码错误")
    token = uuid.uuid4().hex
    TOKENS[token] = r["name"]
    return {"token": token, "name": r["name"]}


@app.get("/api/admin/me")
def me(admin=Depends(require_admin)):
    return {"name": admin}


@app.get("/api/admin/questions")
def admin_questions(role: Optional[str] = None, dim: Optional[str] = None, admin=Depends(require_admin)):
    conn = get_conn()
    sql = "SELECT * FROM question WHERE 1=1"
    args = []
    if role:
        sql += " AND role=?"; args.append(role)
    if dim:
        sql += " AND dim=?"; args.append(dim)
    sql += " ORDER BY role, id"
    rows = execute(conn, sql, args).fetchall()
    conn.close()
    return [row_to_q(r, with_answer=True) for r in rows]


@app.post("/api/admin/questions")
def admin_add_question(body: QuestionBody, admin=Depends(require_admin)):
    conn = get_conn()
    execute(conn,
        """INSERT INTO question (role, type, dim, sub, level, stem, options, answer)
           VALUES (?,?,?,?,?,?,?,?)""",
        (body.role, body.type, body.dim, body.sub, body.level, body.stem,
         json.dumps(body.options, ensure_ascii=False) if body.options else None,
         json.dumps(body.answer, ensure_ascii=False)),
    )
    conn.commit(); conn.close()
    return {"ok": True}


@app.put("/api/admin/questions/{qid}")
def admin_update_question(qid: int, body: QuestionBody, admin=Depends(require_admin)):
    conn = get_conn()
    cur = execute(conn,
        """UPDATE question SET role=?, type=?, dim=?, sub=?, level=?, stem=?, options=?, answer=?
           WHERE id=?""",
        (body.role, body.type, body.dim, body.sub, body.level, body.stem,
         json.dumps(body.options, ensure_ascii=False) if body.options else None,
         json.dumps(body.answer, ensure_ascii=False), qid),
    )
    if cur.rowcount == 0:
        conn.close(); raise HTTPException(status_code=404, detail="题目不存在")
    conn.commit(); conn.close()
    return {"ok": True}


@app.delete("/api/admin/questions/{qid}")
def admin_delete_question(qid: int, admin=Depends(require_admin)):
    conn = get_conn()
    cur = execute(conn, "DELETE FROM question WHERE id=?", (qid,))
    if cur.rowcount == 0:
        conn.close(); raise HTTPException(status_code=404, detail="题目不存在")
    conn.commit(); conn.close()
    return {"ok": True}


@app.get("/api/admin/records")
def admin_records(role: Optional[str] = None, admin=Depends(require_admin)):
    conn = get_conn()
    sql = "SELECT * FROM exam_record"
    args = []
    if role:
        sql += " WHERE role=?"; args.append(role)
    sql += " ORDER BY id DESC"
    rows = execute(conn, sql, args).fetchall()
    out = []
    for r in rows:
        ds = json.loads(r["dim_scores"]) if r["dim_scores"] else {}
        out.append({
            "id": r["id"], "role": r["role"], "school": r["school"],
            "duration_sec": r["duration_sec"], "score": r["score"], "total": r["total"],
            "accuracy": round(r["score"] / r["total"] * 100) if r["total"] else 0,
            "dim_scores": ds, "created_at": r["created_at"],
        })
    conn.close()
    return out


@app.get("/api/admin/records/{rid}")
def admin_record_detail(rid: int, admin=Depends(require_admin)):
    conn = get_conn()
    r = execute(conn, "SELECT * FROM exam_record WHERE id=?", (rid,)).fetchone()
    if not r:
        conn.close()
        raise HTTPException(status_code=404, detail="记录不存在")
    ds = json.loads(r["dim_scores"]) if r["dim_scores"] else {}
    dim_rows = execute(conn, "SELECT code, name, advice FROM dim_map").fetchall()
    dim_map = {d["code"]: {"name": d["name"], "advice": d["advice"]} for d in dim_rows}

    dim_report = []
    for d, st in ds.items():
        rate = round(st["correct"] / st["total"] * 100) if st["total"] else 0
        info = dim_map.get(d, {"name": d, "advice": ""})
        dim_report.append({"dim": d, "name": info["name"], "correct": st["correct"],
                           "total": st["total"], "rate": rate, "advice": info["advice"]})
    dim_report.sort(key=lambda x: x["rate"])
    weak = [x for x in dim_report if x["rate"] < 60]

    ans_rows = execute(conn,
        """SELECT a.question_id, a.chosen, a.correct, a.dim, q.stem, q.type, q.options, q.answer, q.level
           FROM exam_answer a LEFT JOIN question q ON q.id=a.question_id
           WHERE a.record_id=? ORDER BY a.question_id""", (rid,)).fetchall()
    answers = []
    for a in ans_rows:
        answers.append({
            "question_id": a["question_id"], "stem": a["stem"], "type": a["type"],
            "level": a["level"], "dim": a["dim"], "dim_name": dim_map.get(a["dim"], {}).get("name", a["dim"]),
            "options": json.loads(a["options"]) if a["options"] else None,
            "answer": parse_answer(a["answer"]) if a["answer"] is not None else None,
            "chosen": a["chosen"], "correct": a["correct"],
        })
    conn.close()

    total = r["total"]
    return {
        "id": r["id"], "role": r["role"], "school": r["school"],
        "duration_sec": r["duration_sec"], "score": r["score"], "total": total,
        "accuracy": round(r["score"] / total * 100) if total else 0,
        "created_at": r["created_at"],
        "dim_report": dim_report, "weak": weak, "answers": answers,
    }


@app.delete("/api/admin/records/{rid}")
def admin_del_record(rid: int, admin=Depends(require_admin)):
    conn = get_conn()
    execute(conn, "DELETE FROM exam_answer WHERE record_id=?", (rid,))
    execute(conn, "DELETE FROM exam_record WHERE id=?", (rid,))
    conn.commit(); conn.close()
    return {"ok": True}


@app.delete("/api/admin/records")
def admin_clear_records(admin=Depends(require_admin)):
    conn = get_conn()
    execute(conn, "DELETE FROM exam_answer")
    execute(conn, "DELETE FROM exam_record")
    conn.commit(); conn.close()
    return {"ok": True}


@app.get("/api/admin/stats")
def admin_stats(admin=Depends(require_admin)):
    conn = get_conn()
    total = scalar(execute(conn, "SELECT COUNT(*) FROM exam_record"))
    avg = scalar(execute(conn, "SELECT AVG(score*1.0/total) FROM exam_record WHERE total>0"))
    by_role = {}
    for r in execute(conn, "SELECT role, COUNT(*) n, AVG(score*1.0/total) a FROM exam_record WHERE total>0 GROUP BY role"):
        by_role[r["role"]] = {"count": r["n"], "avg_accuracy": round((r["a"] or 0) * 100)}
    conn.close()
    return {"total_records": total, "avg_accuracy": round((avg or 0) * 100), "by_role": by_role}


def _records_rows():
    conn = get_conn()
    rows = execute(conn, "SELECT * FROM exam_record ORDER BY id").fetchall()
    conn.close()
    header = ["记录ID", "提交时间", "身份", "学校", "用时", "得分", "总题数", "正确率(%)", "各知识点得分"]
    data = []
    for r in rows:
        ds = json.loads(r["dim_scores"]) if r["dim_scores"] else {}
        dim_txt = "；".join(f"{k}:{v['correct']}/{v['total']}" for k, v in ds.items())
        m, s = divmod(r["duration_sec"] or 0, 60)
        acc = round(r["score"] / r["total"] * 100) if r["total"] else 0
        data.append([r["id"], r["created_at"], r["role"], r["school"], f"{m}:{s:02d}",
                      r["score"], r["total"], acc, dim_txt])
    return header, data


@app.get("/api/admin/export")
def admin_export(format: str = "csv", admin=Depends(require_admin)):
    header, data = _records_rows()

    if format == "xlsx":
        from openpyxl import Workbook
        wb = Workbook(); ws = wb.active; ws.title = "答题记录"
        ws.append(header)
        for row in data:
            ws.append(row)
        buf = io.BytesIO(); wb.save(buf); buf.seek(0)
        return StreamingResponse(buf,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": "attachment; filename=exam_records.xlsx"})

    if format == "docx":
        from docx import Document
        doc = Document(); doc.add_heading("融合教育培训答题记录", level=1)
        table = doc.add_table(rows=1, cols=len(header)); table.style = "Table Grid"
        for i, h in enumerate(header):
            table.rows[0].cells[i].text = h
        for row in data:
            cells = table.add_row().cells
            for i, v in enumerate(row):
                cells[i].text = str(v)
        buf = io.BytesIO(); doc.save(buf); buf.seek(0)
        return StreamingResponse(buf,
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            headers={"Content-Disposition": "attachment; filename=exam_records.docx"})

    buf = io.StringIO(); buf.write("\ufeff")
    w = csv.writer(buf); w.writerow(header)
    for row in data:
        w.writerow(row)
    buf.seek(0)
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition": "attachment; filename=exam_records.csv"})


@app.get("/api/admin/schools")
def admin_schools(admin=Depends(require_admin)):
    conn = get_conn()
    rows = execute(conn, "SELECT * FROM school ORDER BY stage, name").fetchall()
    conn.close()
    return [dict(r) for r in rows]


class SchoolBody(BaseModel):
    name: str
    stage: Optional[str] = None


@app.post("/api/admin/schools")
def admin_add_school(body: SchoolBody, admin=Depends(require_admin)):
    conn = get_conn()
    try:
        execute(conn, "INSERT INTO school (name, stage) VALUES (?,?)", (body.name, body.stage))
        conn.commit()
    except IntegrityError:
        conn.close(); raise HTTPException(status_code=400, detail="学校已存在")
    conn.close()
    return {"ok": True}


@app.delete("/api/admin/schools/{sid}")
def admin_del_school(sid: int, admin=Depends(require_admin)):
    conn = get_conn()
    execute(conn, "DELETE FROM school WHERE id=?", (sid,))
    conn.commit(); conn.close()
    return {"ok": True}


# ---------- 静态页面 ----------
@app.get("/", response_class=HTMLResponse)
def index():
    with open(os.path.join(STATIC, "index.html"), encoding="utf-8") as f:
        return f.read()


@app.get("/admin", response_class=HTMLResponse)
def admin_page():
    with open(os.path.join(STATIC, "index.html"), encoding="utf-8") as f:
        return f.read()


app.mount("/static", StaticFiles(directory=STATIC), name="static")

if __name__ == "__main__":
    import uvicorn
    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "8000"))
    uvicorn.run(app, host=host, port=port)
