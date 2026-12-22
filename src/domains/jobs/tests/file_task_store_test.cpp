#include "src/adapters/persistence/sqlite/file_task_store.hpp"
#include "src/adapters/platform/temporary_directory.hpp"

#include <future>
#include <iostream>
#include <stdexcept>
#ifndef _WIN32
#include <sys/wait.h>
#include <unistd.h>
#endif

namespace {
using namespace asr::tasks;
const FileTaskRequest request{"/work/meeting.wav", std::string(64, 'a'), R"({"language":"auto"})"};
const std::string settings = R"({"model":"test","backend":"metal"})";
const std::string transcript = R"({"source":{"sha256":")" + request.source_sha256 +
                               R"("},"paragraphs":[{"id":0,"text":"会议"}]})";

void check(bool condition, const char* message) {
    if (!condition) throw std::runtime_error(message);
}

void recover_after_worker_exit(const std::filesystem::path& db) {
    std::string running;
    std::vector<std::string> queued;
    {
        FileTaskStore submitter(db);
        running = submitter.submit(request);
        queued = {submitter.submit(request), submitter.submit(request)};
        check(submitter.queued() == std::vector<std::string>{running, queued[0], queued[1]},
              "queue order must match submission order");
    }
#ifdef _WIN32
    check(FileTaskStore(db).start(running, settings), "start worker fixture");
#else
    const pid_t pid = fork();
    check(pid >= 0, "could not start worker fixture");
    if (pid == 0) {
        FileTaskStore worker(db);
        _exit(worker.start(running, settings) ? 0 : 1);
    }
    int status = 0;
    check(waitpid(pid, &status, 0) == pid && WIFEXITED(status) && WEXITSTATUS(status) == 0,
          "worker must exit without unwinding an active attempt");

#endif
    FileTaskStore restarted(db);
    const auto recovered = restarted.find(running);
    check(recovered && recovered->state == FileTaskState::Running, "an unclean exit must leave the attempt recorded");
    restarted.mark_interrupted();
    const auto interrupted = restarted.find(running);
    check(interrupted && interrupted->state == FileTaskState::Failed && interrupted->error_code == "interrupted",
          "interrupted worker must be visible after restart");
    check(restarted.queued() == queued && !restarted.result(running), "restart must preserve ordered pending work only");
}

void exercise(const std::filesystem::path& db) {
    FileTaskStore worker(db);
    FileTaskStore client(db);
    const auto legacy = worker.submit({request.source_path, request.source_sha256, R"({"speakers":false})"});
    check(client.find(legacy)->request.language == "auto", "older tasks must default to auto language");
    check(!client.find(legacy)->qwen, "existing tasks must keep the native decoder");
    check(!client.find(legacy)->check_facts, "older tasks must not add a second ASR pass");
    const auto checked = worker.submit({request.source_path, request.source_sha256,
        R"({"speakers":true,"qwen":true,"check_facts":true,"check_speakers":true})"});
    check(worker.cancel(checked), "check fixture should be cancellable");
    const auto retried_check = client.retry(checked, request.source_sha256);
    check(retried_check && worker.find(*retried_check)->check_facts && worker.find(*retried_check)->speakers &&
          worker.find(*retried_check)->check_speakers,
          "retry must preserve optional fact review with speakers");
    const auto draft = worker.submit(
        {request.source_path, request.source_sha256, R"({"speakers":false,"qwen":true})", "", "zh"});
    check(worker.cancel(draft), "draft fixture should be cancellable");
    const auto retried_draft = client.retry(draft, request.source_sha256);
    check(retried_draft && worker.find(*retried_draft)->qwen && !worker.find(*retried_draft)->speakers &&
          worker.find(*retried_draft)->request.language == "zh", "retry must preserve the draft engine and hint");
    const auto explicit_language = worker.submit(
        {request.source_path, request.source_sha256, R"({"speakers":false})", "术语", "en"});
    check(client.find(explicit_language)->request.language == "en", "language must survive submission");
    check(worker.cancel(explicit_language), "language fixture should be cancellable");
    const auto language_retry = client.retry(explicit_language, request.source_sha256);
    check(language_retry && worker.find(*language_retry)->request.language == "en" &&
          worker.find(*language_retry)->request.prompt == "术语" && !worker.find(*language_retry)->speakers,
          "retry must retain language with other requested options");
    auto cancelled = worker.submit(request);
    check(client.find(cancelled)->state == FileTaskState::Queued, "submission must be visible across connections");
    check(!worker.publish(cancelled, transcript), "a queued task cannot publish");
    check(worker.start(cancelled, settings) && !client.start(cancelled, settings), "only one worker may claim a task");
    check(client.find(cancelled)->effective_settings_json == settings, "running task must record effective settings");
    check(client.cancel(cancelled) && !client.cancel(cancelled), "cancel is idempotent");
    check(!worker.publish(cancelled, transcript) && !client.result(cancelled), "a cancelled attempt cannot publish");
    check(client.find(cancelled)->state == FileTaskState::Cancelled, "cancellation must be visible");
    check(!client.retry(cancelled, std::string(64, 'b')), "retry must reject changed source bytes");
    auto retry = client.retry(cancelled, request.source_sha256);
    check(retry && *retry != cancelled, "retry must allocate a fresh identity");
    auto attempt = worker.find(*retry);
    check(attempt && attempt->previous_id == cancelled && attempt->attempt == 2 &&
          attempt->request.options_json == request.options_json && attempt->request.source_path == request.source_path,
          "retry must remember its lineage and original request");
    check(!client.retry(*retry, request.source_sha256), "queued attempts cannot be retried");
    check(worker.start(*retry, settings), "queued retry must be claimable");
    check(!worker.publish(*retry, "{"), "incomplete output cannot publish");
    check(!worker.publish(*retry, R"({"paragraphs":[]})"), "a result without source identity cannot publish");
    auto wrong_source = transcript;
    wrong_source.replace(wrong_source.find(request.source_sha256), 64, std::string(64, 'b'));
    check(!worker.publish(*retry, wrong_source), "a result for different source bytes cannot publish");
    check(worker.find(*retry)->state == FileTaskState::Running && !client.result(*retry),
          "source mismatch must preserve the running task without exposing a result");
    check(worker.publish(*retry, transcript), "a running attempt may publish");
    check(!client.cancel(*retry) && !client.fail(*retry, "model_unavailable"), "published success is terminal");
    check(client.result(*retry) == transcript && !client.result(cancelled), "result belongs only to publishing attempt");

    auto failed = worker.submit(request);
    auto interrupted = worker.submit(request);
    auto queued = worker.submit(request);
    check(worker.start(failed, settings) && worker.fail(failed, "model_unavailable"), "failure must be recorded");
    check(worker.start(interrupted, settings), "interrupted fixture must be running");
    {
        FileTaskStore restarted(db);
        restarted.mark_interrupted();
        check(restarted.find(queued)->state == FileTaskState::Queued, "recovery must keep queued tasks");
        check(restarted.find(failed)->error_code == "model_unavailable", "recovery must preserve terminal failure");
        check(restarted.find(interrupted)->state == FileTaskState::Failed &&
              restarted.find(interrupted)->error_code == "interrupted", "recovery must mark old running tasks");
        check(!restarted.publish(interrupted, transcript) && restarted.result(*retry) == transcript,
              "recovery must reject late output and preserve prior publications");
        check(!restarted.find("unknown") && !restarted.result("unknown"), "unknown tasks have no data");
    }

    for (int iteration = 0; iteration < 32; ++iteration) {
        const auto id = worker.submit(request);
        check(worker.start(id, settings), "race fixture must be running");
        std::promise<void> release;
        auto ready = release.get_future();
        auto publish = std::async(std::launch::async, [&] {
            ready.wait();
            return worker.publish(id, transcript);
        });
        release.set_value();
        const bool cancellation_won = client.cancel(id);
        const bool publication_won = publish.get();
        check(cancellation_won != publication_won, "exactly one of cancel and publish must succeed");
        check(client.find(id)->state == (publication_won ? FileTaskState::Succeeded : FileTaskState::Cancelled),
              "final state must reflect the winning transaction");
        check(client.result(id) == (publication_won ? std::optional{transcript} : std::nullopt),
              "result visibility must match the winning transaction");
    }
}
}  // namespace

int main() try {
    const TemporaryDirectory work(std::filesystem::temp_directory_path());
    recover_after_worker_exit(work.path() / "recovery.sqlite3");
    FileTaskStore store(":memory:");
    const auto id = store.submit({"sample.wav", request.source_sha256,
                                  R"({"qwen":true,"transformers":true,"speakers":false})"});
    check(store.cancel(id), "cancel portable worker");
    const auto retry = store.retry(id, request.source_sha256);
    check(retry && store.find(*retry)->transformers, "retry must preserve the selected runtime");
    exercise(work.path() / "tasks.sqlite3");
} catch (const std::exception& error) {
    std::cerr << error.what() << '\n';
    return 1;
}
