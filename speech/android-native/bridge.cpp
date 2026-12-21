// Chronicle's JNI adapter for the pinned NeMo-Speech.cpp streaming API.
#include <jni.h>
#include <cmath>
#include <cstdint>
#include <memory>
#include <stdexcept>
#include <string>
#include <vector>

#include "diar_pipeline.h"

namespace {
using namespace nemo_speech::asr;
constexpr int kSpeakers = 8;
constexpr int kMaxChunk = 16000;

ggml_runtime::Params cpu() {
    ggml_runtime::Params params;
    params.use_gpu = false;
    params.n_threads = 2;
    static char empty[] = "";
    params.pe_bin_path = empty;
    return params;
}

DiarGeometry geometry(int center, int right, int cache) {
    auto plan = DiarGeometry::v3_offline();
    plan.chunk_len = center;
    plan.chunk_right_context = right;
    plan.spkcache_len = cache;
    return plan;
}

struct Engine {
    ggml_runtime::BackendManager backend;
    DiarModel model;
    DiarStream stream;
    int64_t remaining;
    size_t written = 0;
    bool finished = false;

    Engine(const std::string& path, int center, int epoch_ms, int right, int cache)
        : backend(cpu()), model(backend, path), stream(model, geometry(center, right, cache)),
          remaining(16LL * epoch_ms) {
        if (model.cfg().num_speakers != kSpeakers ||
            std::abs(stream.seconds_per_frame() - 0.010) > 1.e-7)
            throw std::runtime_error("Unsupported diarizer");
        // The desktop runtime keeps up to 48 graph shapes. Retain only the steady
        // shape, warm-up steps and a few tails on Android.
        model.model().session()->set_run_cache_capacity(6);
    }

    void restart(int epoch_ms) {
        if (!finished || epoch_ms < 1 || epoch_ms > 600000)
            throw std::logic_error("Cannot start the next epoch");
        // Keep model weights and compiled graphs. Drop AOSC state, features, raw
        // probabilities, audio history, timeline offsets and the prior output cursor.
        stream.reset();
        if (stream.n_frames() != 0 || !stream.frame_probs().empty())
            throw std::runtime_error("Incomplete stream reset");
        remaining = 16LL * epoch_ms;
        written = 0;
        finished = false;
    }

    jfloatArray process(JNIEnv* env, jfloatArray input) {
        if (finished) throw std::logic_error("Closed epoch");
        if (input) {
            const jsize n = env->GetArrayLength(input);
            if (n < 1 || n > kMaxChunk || n > remaining)
                throw std::invalid_argument("Invalid PCM length");
            std::vector<float> samples(n);
            env->GetFloatArrayRegion(input, 0, n, samples.data());
            if (env->ExceptionCheck()) return nullptr;
            for (const auto value : samples)
                if (!std::isfinite(value) || std::abs(value) > 1.f)
                    throw std::invalid_argument("Invalid PCM level");
            stream.feed_audio(samples.data(), n);
            remaining -= n;
        } else {
            finished = true;
            stream.finish();
        }
        const auto& values = stream.frame_probs();
        // Epochs end well before NeMo's optional 20-minute timeline compaction.
        if (stream.frame_probs_base() != 0 || values.size() < written ||
            values.size() % kSpeakers || values.size() > 60100 * kSpeakers)
            throw std::runtime_error("Invalid native timeline");
        for (size_t k = written; k < values.size(); ++k)
            if (!std::isfinite(values[k]) || values[k] < 0.f || values[k] > 1.f)
                throw std::runtime_error("Invalid activity score");
        const auto count = static_cast<jsize>(values.size() - written);
        auto output = env->NewFloatArray(count);
        if (!output) return nullptr;
        if (count) env->SetFloatArrayRegion(output, 0, count, values.data() + written);
        if (!env->ExceptionCheck()) written = values.size();
        return output;
    }
};

void fail(JNIEnv* env, const char* message) {
    if (env->ExceptionCheck()) return;
    auto type = env->FindClass("java/lang/IllegalStateException");
    if (type) env->ThrowNew(type, message);
}
}  // namespace

extern "C" JNIEXPORT jint JNICALL
Java_org_chronicleatlas_speech_NativeDiarizer_bridgeVersionNative(JNIEnv*, jobject) {
    return 3;
}

extern "C" JNIEXPORT jlong JNICALL
Java_org_chronicleatlas_speech_NativeDiarizer_openNative(
        JNIEnv* env, jobject, jbyteArray path, jint center, jint epoch_ms, jint right, jint cache) {
    try {
        if (!path || center < 1 || center > 264 || epoch_ms < 1 || epoch_ms > 600000 ||
            right < 1 || right > 4 || (cache != 128 && cache != 264))
            throw std::invalid_argument("Invalid epoch");
        const auto n = env->GetArrayLength(path);
        if (n <= 0 || n >= 4096) throw std::invalid_argument("Invalid path");
        std::string filename(n, '\0');
        env->GetByteArrayRegion(path, 0, n, reinterpret_cast<jbyte*>(filename.data()));
        if (env->ExceptionCheck()) return 0;
        if (filename.find('\0') != std::string::npos) throw std::invalid_argument("Invalid path");
        return reinterpret_cast<jlong>(new Engine(filename, center, epoch_ms, right, cache));
    } catch (...) {
        fail(env, "Cannot initialize the local diarizer");
        return 0;
    }
}

extern "C" JNIEXPORT jfloatArray JNICALL
Java_org_chronicleatlas_speech_NativeDiarizer_feedNative(
        JNIEnv* env, jobject, jlong handle, jfloatArray samples) {
    try {
        if (!handle) throw std::logic_error("No open epoch");
        return reinterpret_cast<Engine*>(handle)->process(env, samples);
    } catch (...) {
        fail(env, "Native processing failed. Discard this epoch");
        return nullptr;
    }
}

extern "C" JNIEXPORT void JNICALL
Java_org_chronicleatlas_speech_NativeDiarizer_restartNative(
        JNIEnv* env, jobject, jlong handle, jint epoch_ms) {
    try {
        if (!handle) throw std::logic_error("No open model");
        reinterpret_cast<Engine*>(handle)->restart(epoch_ms);
    } catch (...) {
        fail(env, "Cannot reset the local diarization epoch");
    }
}

extern "C" JNIEXPORT void JNICALL
Java_org_chronicleatlas_speech_NativeDiarizer_destroyNative(JNIEnv*, jobject, jlong handle) {
    delete reinterpret_cast<Engine*>(handle);
}
