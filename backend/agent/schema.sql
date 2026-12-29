-- 由 agent.mysql_store 在已选定的库里幂等执行。全部使用事务表。
CREATE TABLE IF NOT EXISTS governance_datasets (
    dataset_id CHAR(35) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
    filename VARCHAR(255) NOT NULL,
    file_type VARCHAR(8) NOT NULL,
    file_path VARCHAR(255) NOT NULL,
    file_size BIGINT UNSIGNED NOT NULL,
    sha256 CHAR(64) CHARACTER SET ascii NOT NULL,
    row_count INT UNSIGNED NOT NULL,
    column_count INT UNSIGNED NOT NULL,
    metadata JSON NOT NULL,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS governance_tasks (
    task_id CHAR(32) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
    case_id VARCHAR(255) NOT NULL,
    mode VARCHAR(24) NOT NULL,
    model_id VARCHAR(255),
    status VARCHAR(24) NOT NULL,
    stage VARCHAR(32) NOT NULL,
    snapshot JSON NOT NULL,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    INDEX idx_status_time(status, updated_at),
    INDEX idx_case_time(case_id, created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS governance_events (
    event_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    task_id CHAR(32) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    status VARCHAR(24) NOT NULL,
    stage VARCHAR(32) NOT NULL,
    message TEXT NOT NULL,
    recorded_at DATETIME(6) NOT NULL,
    INDEX idx_task_events(task_id, event_id),
    FOREIGN KEY (task_id) REFERENCES governance_tasks(task_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS governance_files (
    file_id CHAR(32) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
    task_id CHAR(32) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    category VARCHAR(16) NOT NULL,
    file_type VARCHAR(8) NOT NULL,
    file_name VARCHAR(80) NOT NULL,
    file_path VARCHAR(255) NOT NULL,
    file_size BIGINT UNSIGNED NOT NULL,
    sha256 CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    UNIQUE KEY task_artifact(task_id,category,file_type),
    FOREIGN KEY (task_id) REFERENCES governance_tasks(task_id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS governance_model_configs (
    id VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
    base_url VARCHAR(1024) NOT NULL,
    model VARCHAR(255) NOT NULL,
    encrypted_key BLOB,
    timeout_seconds DOUBLE NOT NULL,
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    INDEX idx_model_created(created_at,id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
