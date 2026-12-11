# -*- coding: utf-8 -*-
"""数据库连接、建表与种子数据导入（SQLite 默认；DATABASE_URL 指向 PostgreSQL/Neon 时切换）。"""
import os, sqlite3, json, hashlib, datetime
CN_TZ = datetime.timezone(datetime.timedelta(hours=8))

BASE = os.path.dirname(os.path.abspath(__file__))


def _load_dotenv():
    """读取项目根目录 .env（注释行跳过）；不覆盖已存在的环境变量。"""
    env_path = os.path.join(BASE, "..", ".env")
    if not os.path.exists(env_path):
        return
    with open(env_path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key, val = key.strip(), val.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = val


_load_dotenv()

DATA_DIR = os.path.join(BASE, "..", "data")
DB_PATH = os.environ.get("DB_FILE", os.path.join(DATA_DIR, "app.db"))
SEED_BANK = os.path.join(DATA_DIR, "seed_bank.json")

# 五类身份（与题库 role 前缀一致）
ROLES = [
    "01-学校管理干部",
    "02-特教班教师",
    "03-资源教师",
    "04-融合教育科任老师",
    "05-融合教育班班主任",
]

# 番禺区学校种子（后台可增删；答题人未找到本校时可在前台手动输入）
SCHOOLS = [
    ("南雅学校", "九年一贯"),
    ("市桥金山谷学校", "九年一贯"),
    ("广东仲元中学附属学校", "九年一贯"),
    ("广东外语外贸大学番禺实验学校", "九年一贯"),
    ("广东番禺中学附属学校", "九年一贯"),
    ("毓贤学校", "九年一贯"),
    ("石楼镇海鸥学校", "九年一贯"),
    ("隽新学校", "九年一贯"),
    ("东风中学", "初中"),
    ("二师附属初级中学", "初中"),
    ("化龙中学", "初中"),
    ("南村中学", "初中"),
    ("南村侨联中学", "初中"),
    ("大石中学", "初中"),
    ("富丽中学", "初中"),
    ("市桥侨联中学", "初中"),
    ("市桥沙头中学", "初中"),
    ("市桥象圣中学", "初中"),
    ("广东仲元中学", "初中"),
    ("广东番禺中学", "初中"),
    ("广东第二师范学院广州南站附属学校", "初中"),
    ("星海中学", "初中"),
    ("桥兴中学", "初中"),
    ("桥城中学", "初中"),
    ("沙湾象达中学", "初中"),
    ("沙湾象骏中学", "初中"),
    ("沙滘中学", "初中"),
    ("洛溪新城中学", "初中"),
    ("番禺区实验中学", "初中"),
    ("石楼中学", "初中"),
    ("石楼镇第二中学", "初中"),
    ("石楼镇莲花山中学", "初中"),
    ("石碁中学", "初中"),
    ("石碁第四中学", "初中"),
    ("育龙中学", "初中"),
    ("钟村中学", "初中"),
    ("东怡小学", "小学"),
    ("东湖洲小学", "小学"),
    ("二师番禺附属小学", "小学"),
    ("亚运城小学", "小学"),
    ("化龙第二小学", "小学"),
    ("化龙镇东沙小学", "小学"),
    ("化龙镇中心小学", "小学"),
    ("化龙镇复甦小学", "小学"),
    ("北城小学", "小学"),
    ("华南师范大学附属广州大学城小学", "小学"),
    ("华南理工大学广州国际校区附属小学", "小学"),
    ("南村镇中心小学", "小学"),
    ("南村镇剑桥郡小学", "小学"),
    ("南村镇南华小学", "小学"),
    ("南村镇员岗剑父小学", "小学"),
    ("南村镇坑头小学", "小学"),
    ("南村镇梅江小学", "小学"),
    ("南村镇樟边小学", "小学"),
    ("南村镇汇贤小学", "小学"),
    ("南村镇里仁洞小学", "小学"),
    ("南村镇雅居乐小学", "小学"),
    ("南站小学", "小学"),
    ("大石中心小学", "小学"),
    ("大石富丽小学", "小学"),
    ("大石小学", "小学"),
    ("大石新联小学", "小学"),
    ("大石河村小学", "小学"),
    ("大石礼村小学", "小学"),
    ("天峰小学", "小学"),
    ("天成小学", "小学"),
    ("天誉小学", "小学"),
    ("天韵小学", "小学"),
    ("富豪山庄小学", "小学"),
    ("小谷围街穗石小学", "小学"),
    ("屏山小学", "小学"),
    ("市桥东城小学", "小学"),
    ("市桥东沙小学", "小学"),
    ("市桥中心小学", "小学"),
    ("市桥侨兴小学", "小学"),
    ("市桥南双玉小学", "小学"),
    ("市桥南新小学", "小学"),
    ("市桥大平小学", "小学"),
    ("市桥大罗小学", "小学"),
    ("市桥实验小学", "小学"),
    ("市桥富都小学", "小学"),
    ("市桥小平小学", "小学"),
    ("市桥左边小学", "小学"),
    ("市桥德兴小学", "小学"),
    ("市桥新世纪小学", "小学"),
    ("市桥横江民生小学", "小学"),
    ("市桥汀根小学", "小学"),
    ("市桥草河小学", "小学"),
    ("市桥蚬涌俊贤小学", "小学"),
    ("市桥锦庭小学", "小学"),
    ("市桥陈涌小学", "小学"),
    ("市桥黄编小学", "小学"),
    ("市桥龙美小学", "小学"),
    ("广东番禺中学教育集团培兰小学", "小学"),
    ("广州大学附属小学", "小学"),
    ("桥东小学", "小学"),
    ("沙头中心小学", "小学"),
    ("沙湾京兆小学", "小学"),
    ("沙湾兴贤小学", "小学"),
    ("沙湾实验小学", "小学"),
    ("沙湾德贤小学", "小学"),
    ("沙湾福涌小学", "小学"),
    ("沙湾红基学校", "小学"),
    ("沙湾荟贤小学", "小学"),
    ("沙湾西村育才小学", "小学"),
    ("沙湾龙岐螺阳小学", "小学"),
    ("洛浦上漖小学", "小学"),
    ("洛浦中心小学", "小学"),
    ("洛浦沙溪小学", "小学"),
    ("洛浦街时代南阳里小学", "小学"),
    ("洛浦街珊瑚湾畔小学", "小学"),
    ("洛浦街西一小学", "小学"),
    ("洛浦街西二小学", "小学"),
    ("洛溪新城小学", "小学"),
    ("洛浦洛溪小学", "小学"),
    ("石壁小学", "小学"),
    ("石楼镇中心小学山海连城学校", "小学"),
    ("石楼镇何澄溪小学", "小学"),
    ("石楼镇南派小学", "小学"),
    ("石楼镇清流小学", "小学"),
    ("石楼镇联围小学", "小学"),
    ("石楼镇莲花山小学", "小学"),
    ("石楼镇赤岗小学", "小学"),
    ("石楼镇重文小学", "小学"),
    ("石碁傍江东小学", "小学"),
    ("石碁新桥小学", "小学"),
    ("石碁旧水坑小学", "小学"),
    ("石碁水濂小学", "小学"),
    ("石碁沙涌小学", "小学"),
    ("石碁石岗小学", "小学"),
    ("石碁罗家桥虹小学", "小学"),
    ("石碁茶东小学", "小学"),
    ("石碁镇凌边小学", "小学"),
    ("石碁镇前锋小学", "小学"),
    ("石碁镇小龙小学", "小学"),
    ("石碁镇文边小学", "小学"),
    ("石碁镇桥山小学", "小学"),
    ("石碁镇永善小学", "小学"),
    ("石碁镇海傍小学", "小学"),
    ("石碁镇石碁小学", "小学"),
    ("石碁镇茂生小学", "小学"),
    ("石碁镇金山小学", "小学"),
    ("石碁镇韵琴小学", "小学"),
    ("育英小学", "小学"),
    ("西丽小学", "小学"),
    ("钟一小学", "小学"),
    ("钟村第二小学", "小学"),
    ("钟村谢村小学", "小学"),
    ("钟村镇中心小学", "小学"),
    ("韦大小学", "小学"),
]


# ---------- 数据库连接（默认 SQLite；DATABASE_URL 指向 PostgreSQL/Neon 时切换） ----------
DB_URL = os.environ.get("DATABASE_URL", "")
IS_PG = DB_URL.startswith("postgres")


def get_conn():
    if IS_PG:
        import psycopg2
        from psycopg2.extras import RealDictCursor
        return psycopg2.connect(DB_URL, cursor_factory=RealDictCursor)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


if IS_PG:
    import psycopg2 as _pg
    IntegrityError = _pg.IntegrityError
else:
    IntegrityError = sqlite3.IntegrityError


def _q(sql):
    return sql.replace("?", "%s") if IS_PG else sql


def execute(conn, sql, args=()):
    cur = conn.cursor()
    cur.execute(_q(sql), tuple(args))
    return cur


def scalar(cur):
    row = cur.fetchone()
    if row is None:
        return 0
    return list(row.values())[0] if IS_PG else row[0]


def insert_id(conn, sql, args=()):
    if IS_PG:
        cur = conn.cursor()
        cur.execute(_q(sql.rstrip().rstrip(";") + " RETURNING id"), tuple(args))
        return cur.fetchone()["id"]
    cur = conn.cursor()
    cur.execute(sql, tuple(args))
    return cur.lastrowid


def hash_pwd(pwd: str) -> str:
    return hashlib.sha256(("fusion::" + pwd).encode("utf-8")).hexdigest()


SQLITE_DDL = """
CREATE TABLE IF NOT EXISTS admin (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    name TEXT
);
CREATE TABLE IF NOT EXISTS school (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL,
    stage TEXT
);
CREATE TABLE IF NOT EXISTS dim_map (
    code TEXT PRIMARY KEY,
    name TEXT,
    module TEXT,
    advice TEXT
);
CREATE TABLE IF NOT EXISTS question (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    role TEXT NOT NULL,
    type TEXT NOT NULL,
    dim TEXT NOT NULL,
    sub TEXT,
    level TEXT,
    stem TEXT NOT NULL,
    options TEXT,
    answer TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS exam_record (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    role TEXT NOT NULL,
    school TEXT,
    duration_sec INTEGER,
    score INTEGER,
    total INTEGER,
    dim_scores TEXT,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS exam_answer (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    record_id INTEGER NOT NULL,
    question_id INTEGER,
    chosen TEXT,
    correct INTEGER,
    dim TEXT,
    FOREIGN KEY (record_id) REFERENCES exam_record(id) ON DELETE CASCADE
);
"""

PG_DDL = """
CREATE TABLE IF NOT EXISTS admin (
    id SERIAL PRIMARY KEY,
    username TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    name TEXT
);
CREATE TABLE IF NOT EXISTS school (
    id SERIAL PRIMARY KEY,
    name TEXT UNIQUE NOT NULL,
    stage TEXT
);
CREATE TABLE IF NOT EXISTS dim_map (
    code TEXT PRIMARY KEY,
    name TEXT,
    module TEXT,
    advice TEXT
);
CREATE TABLE IF NOT EXISTS question (
    id SERIAL PRIMARY KEY,
    role TEXT NOT NULL,
    type TEXT NOT NULL,
    dim TEXT NOT NULL,
    sub TEXT,
    level TEXT,
    stem TEXT NOT NULL,
    options TEXT,
    answer TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS exam_record (
    id SERIAL PRIMARY KEY,
    role TEXT NOT NULL,
    school TEXT,
    duration_sec INTEGER,
    score INTEGER,
    total INTEGER,
    dim_scores TEXT,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS exam_answer (
    id SERIAL PRIMARY KEY,
    record_id INTEGER NOT NULL,
    question_id INTEGER,
    chosen TEXT,
    correct INTEGER,
    dim TEXT,
    FOREIGN KEY (record_id) REFERENCES exam_record(id) ON DELETE CASCADE
);
"""


def init_db():
    os.makedirs(DATA_DIR, exist_ok=True)
    conn = get_conn()
    c = conn.cursor()
    if IS_PG:
        for stmt in PG_DDL.strip().split(";"):
            if stmt.strip():
                c.execute(_q(stmt))
    else:
        c.executescript(SQLITE_DDL)

    # 默认管理员（原型账号，上线前请修改密码）
    if scalar(execute(conn, "SELECT COUNT(*) FROM admin")) == 0:
        execute(conn,
            "INSERT INTO admin (username, password_hash, name) VALUES (?,?,?)",
            ("admin", hash_pwd("admin123"), "系统管理员"))

    # 学校种子
    if scalar(execute(conn, "SELECT COUNT(*) FROM school")) == 0:
        c.executemany(_q("INSERT INTO school (name, stage) VALUES (?,?)"), SCHOOLS)

    # 题库与知识点字典种子：建议每次启动同步刷新；题目仅在空库时导入
    if os.path.exists(SEED_BANK):
        with open(SEED_BANK, encoding="utf-8") as f:
            bank = json.load(f)
        for code, d in bank["dim_map"].items():
            if IS_PG:
                execute(conn,
                    """INSERT INTO dim_map (code, name, module, advice) VALUES (?,?,?,?)
                       ON CONFLICT (code) DO UPDATE SET
                       name=EXCLUDED.name, module=EXCLUDED.module, advice=EXCLUDED.advice""",
                    (code, d["name"], d["module"], d["advice"]))
            else:
                execute(conn,
                    "INSERT OR REPLACE INTO dim_map (code, name, module, advice) VALUES (?,?,?,?)",
                    (code, d["name"], d["module"], d["advice"]))
        if scalar(execute(conn, "SELECT COUNT(*) FROM question")) == 0:
            for q in bank["questions"]:
                execute(conn,
                    """INSERT INTO question (role, type, dim, sub, level, stem, options, answer)
                       VALUES (?,?,?,?,?,?,?,?)""",
                    (q["role"], q["type"], q["dim"], q.get("sub"), q["level"],
                     q["stem"],
                     json.dumps(q["options"], ensure_ascii=False) if q["options"] else None,
                     json.dumps(q["answer"], ensure_ascii=False)))
    conn.commit()
    conn.close()


def now_str():
    return datetime.datetime.now(CN_TZ).strftime("%Y-%m-%d %H:%M:%S")
