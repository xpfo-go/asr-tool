#include "tasks/file_task_store.hpp"

#include <sqlite3.h>

#include <initializer_list>
#include <stdexcept>

namespace asr::tasks {
namespace {

void require_ok(sqlite3* db, int result) {
    if (result != SQLITE_OK)
        throw std::runtime_error(db ? sqlite3_errmsg(db) : sqlite3_errstr(result));
}

class Statement {
public:
    Statement(sqlite3* db, const char* sql, std::initializer_list<const std::string*> arguments)
        : db_(db) {
        sqlite3_stmt* statement = nullptr;
        const int status = sqlite3_prepare_v2(db, sql, -1, &statement, nullptr);
        statement_.reset(statement);
        require_ok(db, status);
        int index = 1;
        for (const auto* argument : arguments) {
            require_ok(db, sqlite3_bind_text64(statement, index++, argument->data(), argument->size(),
                                               SQLITE_TRANSIENT, SQLITE_UTF8));
        }
    }

    bool row() {
        const int result = sqlite3_step(statement_.get());
        if (result == SQLITE_ROW) return true;
        if (result == SQLITE_DONE) return false;
        require_ok(db_, result);
        return false;
    }

    int integer(int index) const { return sqlite3_column_int(statement_.get(), index); }

    std::string text(int index) const {
        const auto* value = sqlite3_column_text(statement_.get(), index);
        if (!value) throw std::runtime_error("Missing task store value");
        return {reinterpret_cast<const char*>(value),
                static_cast<size_t>(sqlite3_column_bytes(statement_.get(), index))};
    }

    std::optional<std::string> optional_text(int index) const {
        if (sqlite3_column_type(statement_.get(), index) == SQLITE_NULL) return std::nullopt;
        return text(index);
    }

private:
    sqlite3* db_;
    std::unique_ptr<sqlite3_stmt, decltype(&sqlite3_finalize)> statement_{nullptr, sqlite3_finalize};
};

constexpr auto schema = R"sql(
    CREATE TABLE IF NOT EXISTS file_tasks (
        id TEXT PRIMARY KEY NOT NULL DEFAULT (lower(hex(randomblob(16)))),
        previous_id TEXT REFERENCES file_tasks(id),
        attempt INTEGER NOT NULL DEFAULT 1 CHECK (attempt >= 1),
        state TEXT NOT NULL DEFAULT 'queued'
              CHECK (state IN ('queued', 'running', 'succeeded', 'failed', 'cancelled')),
        source_path TEXT NOT NULL CHECK (length(source_path) > 0),
        source_sha256 TEXT NOT NULL
                      CHECK (length(source_sha256) = 64 AND source_sha256 NOT GLOB '*[^0-9a-f]*'),
        options_json TEXT NOT NULL CHECK (json_type(options_json) = 'object'),
        effective_settings_json TEXT CHECK (json_type(effective_settings_json) = 'object'),
        error_code TEXT,
        result_json TEXT CHECK (result_json IS NULL OR coalesce(json_type(result_json, '$.paragraphs'), '') = 'array'),
        CHECK ((state = 'succeeded') = (result_json IS NOT NULL)),
        CHECK ((state = 'failed') = (error_code IS NOT NULL)),
        CHECK (error_code IS NULL OR length(error_code) > 0),
        CHECK (state NOT IN ('running', 'succeeded', 'failed') OR effective_settings_json IS NOT NULL)
    )
)sql";

FileTaskState parse_state(const std::string& state) {
    if (state == "queued") return FileTaskState::Queued;
    if (state == "running") return FileTaskState::Running;
    if (state == "succeeded") return FileTaskState::Succeeded;
    if (state == "failed") return FileTaskState::Failed;
    if (state == "cancelled") return FileTaskState::Cancelled;
    throw std::runtime_error("Unknown file task state");
}

}  // namespace

struct FileTaskStore::Impl {
    std::unique_ptr<sqlite3, decltype(&sqlite3_close)> connection{nullptr, sqlite3_close};

    explicit Impl(const std::filesystem::path& path) {
        sqlite3* db = nullptr;
        const int status = sqlite3_open_v2(path.c_str(), &db,
                                           SQLITE_OPEN_READWRITE | SQLITE_OPEN_CREATE, nullptr);
        connection.reset(db);
        require_ok(db, status);
        require_ok(db, sqlite3_busy_timeout(db, 3000));
        execute("PRAGMA foreign_keys = ON");
        execute("PRAGMA synchronous = FULL");
        execute(schema);
        execute("CREATE TABLE IF NOT EXISTS file_task_staging ("
                "task_id TEXT PRIMARY KEY REFERENCES file_tasks(id), name TEXT NOT NULL)");
    }

    bool execute(const char* sql, std::initializer_list<const std::string*> values = {}) {
        Statement statement(connection.get(), sql, values);
        if (statement.row()) throw std::runtime_error("Unexpected task store result");
        return sqlite3_changes(connection.get()) != 0;
    }

    std::optional<std::string> returning_text(const char* sql,
                                              std::initializer_list<const std::string*> values) {
        Statement statement(connection.get(), sql, values);
        if (!statement.row()) return std::nullopt;
        auto value = statement.text(0);
        if (statement.row()) throw std::runtime_error("Expected one task store result");
        return value;
    }
};

FileTaskStore::FileTaskStore(const std::filesystem::path& database)
    : impl_(std::make_unique<Impl>(database)) {}
FileTaskStore::~FileTaskStore() = default;

std::string FileTaskStore::submit(const FileTaskRequest& request) {
    return impl_->returning_text(R"sql(
        WITH options(value) AS (
            SELECT CASE WHEN ?4 = '' THEN ?3 ELSE json_set(?3, '$.prompt', ?4) END
        )
        INSERT INTO file_tasks (source_path, source_sha256, options_json)
        SELECT ?1, ?2, CASE WHEN ?5 = 'auto' THEN value ELSE json_set(value, '$.language', ?5) END
        FROM options RETURNING id
    )sql", {&request.source_path, &request.source_sha256, &request.options_json, &request.prompt,
            &request.language}).value();
}

std::optional<FileTask> FileTaskStore::find(const std::string& id) {
    Statement query(impl_->connection.get(), R"sql(
        SELECT id, previous_id, attempt, state, source_path, source_sha256, options_json,
               effective_settings_json, error_code, coalesce(json_extract(options_json, '$.prompt'), ''),
               coalesce(json_extract(options_json, '$.speakers'), 1),
               coalesce(json_extract(options_json, '$.language'), 'auto')
        FROM file_tasks WHERE id = ?1
    )sql", {&id});
    if (!query.row()) return std::nullopt;
    return FileTask{query.text(0), query.optional_text(1), query.integer(2), parse_state(query.text(3)),
                    {query.text(4), query.text(5), query.text(6), query.text(9), query.text(11)},
                    query.optional_text(7), query.optional_text(8), query.integer(10) != 0};
}

std::vector<std::string> FileTaskStore::queued() {
    Statement query(impl_->connection.get(), "SELECT id FROM file_tasks WHERE state = 'queued' ORDER BY rowid", {});
    std::vector<std::string> ids;
    while (query.row()) ids.push_back(query.text(0));
    return ids;
}

bool FileTaskStore::start(const std::string& id, const std::string& effective_settings_json) {
    return impl_->execute(R"sql(
        UPDATE file_tasks SET state = 'running', effective_settings_json = ?2
        WHERE id = ?1 AND state = 'queued'
    )sql", {&id, &effective_settings_json});
}

bool FileTaskStore::cancel(const std::string& id) {
    return impl_->execute(R"sql(
        UPDATE file_tasks SET state = 'cancelled' WHERE id = ?1 AND state IN ('queued', 'running')
    )sql", {&id});
}

bool FileTaskStore::fail(const std::string& id, const std::string& error_code) {
    return impl_->execute(R"sql(
        UPDATE file_tasks SET state = 'failed', error_code = ?2 WHERE id = ?1 AND state = 'running'
    )sql", {&id, &error_code});
}

bool FileTaskStore::publish(const std::string& id, const std::string& transcript_json) {
    return impl_->execute(R"sql(
        UPDATE file_tasks SET state = 'succeeded', result_json = ?2 WHERE id = ?1 AND state = 'running'
        AND CASE WHEN json_valid(?2) THEN
            json_extract(?2, '$.source.sha256') = source_sha256
            AND json_type(?2, '$.paragraphs') = 'array'
        ELSE 0 END
    )sql", {&id, &transcript_json});
}

std::optional<std::string> FileTaskStore::result(const std::string& id) {
    return impl_->returning_text("SELECT result_json FROM file_tasks WHERE id = ?1 AND state = 'succeeded'", {&id});
}

std::optional<std::string> FileTaskStore::retry(const std::string& id, const std::string& verified_source_sha256) {
    return impl_->returning_text(R"sql(
        INSERT INTO file_tasks (previous_id, attempt, source_path, source_sha256, options_json)
        SELECT id, attempt + 1, source_path, source_sha256, options_json
        FROM file_tasks WHERE id = ?1 AND source_sha256 = ?2 AND state IN ('succeeded', 'failed', 'cancelled')
        RETURNING id
    )sql", {&id, &verified_source_sha256});
}

std::optional<std::string> FileTaskStore::staging_name(const std::string& id) {
    return impl_->returning_text("SELECT name FROM file_task_staging WHERE task_id = ?1", {&id});
}

void FileTaskStore::remember_staging(const std::string& id, const std::string& name) {
    impl_->execute("INSERT INTO file_task_staging (task_id, name) VALUES (?1, ?2)", {&id, &name});
}

std::vector<std::pair<std::string, std::string>> FileTaskStore::staging() {
    Statement query(impl_->connection.get(), "SELECT task_id, name FROM file_task_staging", {});
    std::vector<std::pair<std::string, std::string>> entries;
    while (query.row()) entries.emplace_back(query.text(0), query.text(1));
    return entries;
}

void FileTaskStore::forget_staging(const std::string& id) {
    impl_->execute("DELETE FROM file_task_staging WHERE task_id = ?1", {&id});
}

void FileTaskStore::mark_interrupted() {
    impl_->execute("UPDATE file_tasks SET state = 'failed', error_code = 'interrupted' WHERE state = 'running'");
}

}  // namespace asr::tasks
