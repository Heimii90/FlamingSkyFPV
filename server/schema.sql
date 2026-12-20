-- FlamingSkyFPV 后端建表脚本（CloudBase PG 模式 / 标准 PostgreSQL）
-- 用法：CloudBase 控制台 → PostgreSQL → SQL 编辑器 → 粘贴全部内容 → 执行，一次即可。
-- 说明：REST API 无法执行 DDL，所以表要在这里手动建；重复执行是安全的（IF NOT EXISTS）。
-- 注意：表必须建在 public schema（REST API 只支持 public）。

CREATE TABLE IF NOT EXISTS users (
    id          VARCHAR(64) PRIMARY KEY,
    username    VARCHAR(128) NOT NULL UNIQUE,
    password    VARCHAR(256) NOT NULL,
    nickname    VARCHAR(256) NOT NULL,
    created_at  DOUBLE PRECISION NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    token       VARCHAR(128) PRIMARY KEY,
    user_id     VARCHAR(64) NOT NULL,
    created_at  DOUBLE PRECISION NOT NULL
);

CREATE TABLE IF NOT EXISTS tournaments (
    id          VARCHAR(128) PRIMARY KEY,
    name        VARCHAR(256) NOT NULL,
    track_id    VARCHAR(128) NOT NULL DEFAULT '',
    track_name  VARCHAR(256) NOT NULL DEFAULT '',
    laps        INTEGER NOT NULL DEFAULT 3,
    status      VARCHAR(32) NOT NULL DEFAULT 'upcoming',
    start_at    DOUBLE PRECISION NOT NULL DEFAULT 0,
    end_at      DOUBLE PRECISION NOT NULL DEFAULT 0,
    description TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS entries (
    id            BIGSERIAL PRIMARY KEY,
    tournament_id VARCHAR(128) NOT NULL,
    user_id       VARCHAR(64) NOT NULL,
    username      VARCHAR(128) NOT NULL,
    nickname      VARCHAR(256) NOT NULL,
    total_time    DOUBLE PRECISION NOT NULL,
    lap_times     TEXT NOT NULL,
    drone_preset  VARCHAR(128) NOT NULL DEFAULT '',
    submitted_at  DOUBLE PRECISION NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_entries_tid ON entries(tournament_id);

-- 演示赛事（幂等：已存在则忽略）
INSERT INTO tournaments
    (id, name, track_id, track_name, laps, status, start_at, end_at, description)
VALUES
    ('demo-spring', '春季花飞公开赛', '', '任意赛道', 3, 'ongoing',
     EXTRACT(EPOCH FROM NOW()) - 86400, EXTRACT(EPOCH FROM NOW()) + 7 * 86400,
     '演示赛事：任意赛道上传成绩即可上榜。'),
    ('demo-timing', '计时挑战赛', '', '任意赛道', 1, 'upcoming',
     EXTRACT(EPOCH FROM NOW()) + 3 * 86400, EXTRACT(EPOCH FROM NOW()) + 10 * 86400,
     '演示赛事：单圈计时。')
ON CONFLICT (id) DO NOTHING;
