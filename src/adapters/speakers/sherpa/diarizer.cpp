#include "src/domains/meetings/assignment.hpp"
#include "src/adapters/speakers/sherpa/diarizer.hpp"
#include "src/domains/models/model_manager.hpp"
#include "src/domains/meetings/speaker_refinement.hpp"

#include <sherpa-onnx/c-api/c-api.h>

#include <algorithm>
#include <cstdio>
#include <cmath>
#include <exception>
#include <istream>
#include <limits>
#include <memory>
#include <ostream>
#include <stdexcept>

namespace {

#if defined(__APPLE__) && defined(__aarch64__)
constexpr int kDiarizationThreads = 4;
#else
constexpr int kDiarizationThreads = 2;
#endif

struct ProgressReport {
    const SpeakerProgressSink& sink;
    int last_logged = -10;
    int last_published = -1;
    std::exception_ptr error{};
};

int32_t report_progress(int32_t done, int32_t total, void* data) noexcept {
    if (total <= 0 || done < 0 || done > total) return 0;
    auto& report = *static_cast<ProgressReport*>(data);
    const auto percent = static_cast<int>(static_cast<int64_t>(done) * 100 / total);
    if (percent >= report.last_logged + 10) {
        (void)fprintf(stderr, "[INFO] 说话人分析: %d%%\n", percent);
        report.last_logged = percent;
    }
    if (report.sink && !report.error && percent > report.last_published) {
        try {
            report.sink(static_cast<std::size_t>(done), static_cast<std::size_t>(total));
            report.last_published = percent;
        } catch (...) {
            report.error = std::current_exception();
        }
    }
    return 0;
}

std::vector<SpeakerTurn> process(const SherpaOnnxOfflineSpeakerDiarization* sd,
                                 PcmView samples, ProgressReport* report = nullptr) {
    using Result = std::unique_ptr<const SherpaOnnxOfflineSpeakerDiarizationResult,
                                  decltype(&SherpaOnnxOfflineSpeakerDiarizationDestroyResult)>;
    const auto n = static_cast<int32_t>(samples.size());
    Result result(report ? SherpaOnnxOfflineSpeakerDiarizationProcessWithCallback(
                              sd, samples.data(), n, report_progress, report)
                         : SherpaOnnxOfflineSpeakerDiarizationProcess(sd, samples.data(), n),
                  SherpaOnnxOfflineSpeakerDiarizationDestroyResult);
    if (report && report->error) std::rethrow_exception(report->error);
    if (!result) return {};
    using Turns = std::unique_ptr<const SherpaOnnxOfflineSpeakerDiarizationSegment,
                                 decltype(&SherpaOnnxOfflineSpeakerDiarizationDestroySegment)>;
    Turns turns(SherpaOnnxOfflineSpeakerDiarizationResultSortByStartTime(result.get()),
                SherpaOnnxOfflineSpeakerDiarizationDestroySegment);
    const int count = SherpaOnnxOfflineSpeakerDiarizationResultGetNumSegments(result.get());
    std::vector<SpeakerTurn> output;
    for (int i = 0; turns && i < count; ++i) {
        output.push_back({turns.get()[i].start * 1000.0, turns.get()[i].end * 1000.0,
                          turns.get()[i].speaker, turns.get()[i].confidence});
    }
    return output;
}

class VoiceExtractor {
    using Extractor = std::unique_ptr<const SherpaOnnxSpeakerEmbeddingExtractor,
                                     decltype(&SherpaOnnxDestroySpeakerEmbeddingExtractor)>;
    Extractor extractor{nullptr, SherpaOnnxDestroySpeakerEmbeddingExtractor};
    const std::string filename;
    int threads_;
public:
    explicit VoiceExtractor(const std::filesystem::path& model, int threads)
        : filename(model.string()), threads_(threads) {}

    std::vector<float> operator()(PcmView samples) {
        // Lazy loading avoids initializing a model when seeds or the work budget are insufficient.
        if (!extractor) {
            SherpaOnnxSpeakerEmbeddingExtractorConfig config{};
            config.model = filename.c_str();
            config.num_threads = threads_;
            config.provider = "cpu";
            extractor.reset(SherpaOnnxCreateSpeakerEmbeddingExtractor(&config));
            if (!extractor) throw std::runtime_error("Speaker refinement model initialization failed");
        }
        using Stream = std::unique_ptr<const SherpaOnnxOnlineStream, decltype(&SherpaOnnxDestroyOnlineStream)>;
        Stream stream(SherpaOnnxSpeakerEmbeddingExtractorCreateStream(extractor.get()), SherpaOnnxDestroyOnlineStream);
        if (!stream) throw std::runtime_error("Speaker refinement stream initialization failed");
        SherpaOnnxOnlineStreamAcceptWaveform(stream.get(), 16000, samples.data(),
                                           static_cast<int32_t>(samples.size()));
        SherpaOnnxOnlineStreamInputFinished(stream.get());
        if (!SherpaOnnxSpeakerEmbeddingExtractorIsReady(extractor.get(), stream.get()))
            throw std::runtime_error("Speaker refinement embedding not ready");
        using Embedding = std::unique_ptr<const float, decltype(&SherpaOnnxSpeakerEmbeddingExtractorDestroyEmbedding)>;
        Embedding value(SherpaOnnxSpeakerEmbeddingExtractorComputeEmbedding(extractor.get(), stream.get()),
                        SherpaOnnxSpeakerEmbeddingExtractorDestroyEmbedding);
        const int dimension = SherpaOnnxSpeakerEmbeddingExtractorDim(extractor.get());
        if (!value || dimension <= 0) throw std::runtime_error("Speaker refinement embedding failed");
        return std::vector<float>(value.get(), value.get() + dimension);
    }
};

}  // namespace

std::vector<SpeakerTurn> diarize(PcmView samples,
                                const std::filesystem::path& model_dir,
                                std::string& error, std::string& model_name,
                                const SpeakerProgressSink& progress,
                                bool check_single_speaker) try {
    error.clear();
    model_name.clear();
    const std::string segmentation = (model_dir / "segmentation.onnx").string();
    if (samples.empty() || samples.size() > static_cast<size_t>(std::numeric_limits<int32_t>::max())) {
        error = "音频为空或超过说话人分析长度限制";
        return {};
    }
    std::error_code ec;
    const bool updated_embedding =
        std::filesystem::file_size(model_dir / SPEAKER_MODEL_FILENAME, ec) == 39593761 && !ec;
    const std::string embedding = (model_dir / (updated_embedding ? SPEAKER_MODEL_FILENAME :
                                                               LEGACY_SPEAKER_MODEL_FILENAME)).string();
    if (std::filesystem::file_size(segmentation, ec) != 5992913 || ec ||
        std::filesystem::file_size(embedding, ec) != (updated_embedding ? 39593761 : 26530550) || ec) {
        error = "说话人模型缺失或不完整，请先运行 asr-tool --prepare-models";
        return {};
    }
    SherpaOnnxOfflineSpeakerDiarizationConfig config{};
    config.segmentation.pyannote.model = segmentation.c_str();
    config.segmentation.pyannote.window_shift_ratio = 0.5f;
    config.segmentation.num_threads = kDiarizationThreads;
    config.segmentation.provider = "cpu";
    config.embedding.model = embedding.c_str();
    config.embedding.num_threads = kDiarizationThreads;
    config.embedding.provider = "cpu";
    config.clustering.num_clusters = -1;
    config.clustering.threshold = updated_embedding ? 1.05f : 0.6f;
    if (!updated_embedding) {
        error = "使用已有 WeSpeaker 模型；可在联网时运行 asr-tool --prepare-models 更新会议模型";
    }
    (void)fprintf(stderr, "[INFO] 说话人模型: %s\n",
                  updated_embedding ? SPEAKER_MODEL_FILENAME : LEGACY_SPEAKER_MODEL_FILENAME);
    config.clustering.compute_confidence = 1;
    config.min_duration_on = 0.2f;
    config.min_duration_off = 0.3f;

    using Diarizer = std::unique_ptr<const SherpaOnnxOfflineSpeakerDiarization,
                                   decltype(&SherpaOnnxDestroyOfflineSpeakerDiarization)>;
    Diarizer sd(SherpaOnnxCreateOfflineSpeakerDiarization(&config),
                SherpaOnnxDestroyOfflineSpeakerDiarization);
    if (!sd || SherpaOnnxOfflineSpeakerDiarizationGetSampleRate(sd.get()) != 16000) {
        error = "说话人模型初始化失败或采样率不兼容";
        return {};
    }
    const bool check = check_single_speaker && updated_embedding;
    int offset = 0;
    SpeakerProgressSink staged = [&](size_t done, size_t total) {
        if (progress) progress(offset + (offset ? 20 : 80) * done / total, 100);
    };
    ProgressReport report{check ? staged : progress};
    auto output = process(sd.get(), samples, &report);
    if (check && !output.empty()) {
        offset = 80;
        ProgressReport second{staged};
        try {
            // One full pyannote window bypasses clustering in sherpa-onnx.
            // Keep its short turns, without the global two-second ID filter.
            const bool recovered = recover_second_speaker(output, samples.size() / 16,
                [&](size_t start_ms) {
                    return process(sd.get(), {samples.data() + start_ms * 16, 160000});
                }, [&]() {
                    config.clustering.num_clusters = 2;
                    SherpaOnnxOfflineSpeakerDiarizationSetConfig(sd.get(), &config);
                    auto pair = process(sd.get(), samples, &second);
                    normalize_speakers(pair);
                    return pair;
                });
            if (recovered) (void)fprintf(stderr, "[INFO] 单人判断复核后保留两名说话人\n");
        } catch (const std::exception&) {
            if (second.error) std::rethrow_exception(second.error);
            (void)fprintf(stderr, "[WARN] 单人判断复核失败，保留原有说话人\n");
        }
        if (progress && second.last_published < 100) progress(100, 100);
    }
    normalize_speakers(output);
    if (output.empty()) {
        error = "未检测到可区分的说话人";
    } else {
        model_name = updated_embedding ? SPEAKER_MODEL_FILENAME : LEGACY_SPEAKER_MODEL_FILENAME;
    }
    return output;
} catch (const std::exception& e) {
    error = "说话人分析失败，请检查本地模型: " + std::string(e.what());
    return {};
} catch (...) {
    error = "Speaker analysis failed; check local models";
    return {};
}

bool stream_speaker_vectors(const std::filesystem::path& model_dir, size_t count,
                            std::istream& input, std::ostream& output) try {
    const auto model = model_dir / SPEAKER_MODEL_FILENAME;
    if (count == 0 || count > 4096 || std::filesystem::file_size(model) != 39593761) return false;
    VoiceExtractor extract(model, 2);
    std::vector<float> pcm(24000);
    // One request, one response. No voice vectors or audio on disk.
    for (size_t i = 0; i < count; ++i) {
        if (!input.read(reinterpret_cast<char*>(pcm.data()), pcm.size() * sizeof(float)) ||
            !std::all_of(pcm.begin(), pcm.end(), [](float x) { return std::isfinite(x); })) return false;
        const auto vector = extract(pcm);
        if (vector.size() != 512 ||
            !output.write(reinterpret_cast<const char*>(vector.data()), vector.size() * sizeof(float)).flush())
            return false;
    }
    return input.peek() == EOF;
} catch (const std::exception&) {
    return false;
}

size_t refine_diarization(PcmView samples,
                         const std::filesystem::path& model_dir,
                         std::vector<SpeakerTurn>& turns, std::string& error) try {
    error.clear();
    if (samples.empty() || turns.empty()) return 0;
    const auto model = model_dir / SPEAKER_MODEL_FILENAME;
    std::error_code ec;
    if (std::filesystem::file_size(model, ec) != 39593761 || ec) {
        error = "Speaker refinement skipped: updated ERes2Net model unavailable";
        return 0;
    }
    VoiceExtractor extract(model, 1);
    auto result = refine_speaker_turns(turns, [&](double start, double end) {
        if (!std::isfinite(start) || !std::isfinite(end) || start < 0 || end * 16 > samples.size())
            throw std::runtime_error("Speaker refinement range outside audio");
        const auto first = static_cast<size_t>(std::llround(start * 16));
        const auto last = static_cast<size_t>(std::llround(end * 16));
        if (last <= first || last > samples.size() || last - first > 48000)
            throw std::runtime_error("Invalid speaker refinement crop");
        return extract({samples.data() + first, last - first});
    });
    error = result.notice;
    if (result.changed_regions) turns.swap(result.turns);
    (void)fprintf(stderr, "[INFO] 说话人复核: %zu 处调整, %zu 次声纹提取, %zu 个可靠说话人%s%s\n",
                  result.changed_regions, result.embeddings_requested, result.reliable_speakers,
                  error.empty() ? "" : "; ", error.c_str());
    return result.changed_regions;
} catch (const std::exception& e) {
    error = "Speaker refinement failed; original turns retained: " + std::string(e.what());
    return 0;
} catch (...) {
    error = "Speaker refinement failed; original turns retained";
    return 0;
}
