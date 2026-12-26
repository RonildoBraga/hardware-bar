// Private x64 bridge for the C++ interface shipped with NVIDIA FrameView.
// One worker owns one session. The SDK owns the pipe handle.
#include <windows.h>
#include <FvSDK.h>

#define CT_API extern "C" __declspec(dllexport)
static FvSession session = nullptr;
static HANDLE frames = nullptr;
static bool initialized = false;

CT_API int openFrames() {
    auto result = FvSDK_Initialize();
    if (result != FV_SUCCESS) return result;
    initialized = true;
    result = FvSDK_CreateSession(&session);
    if (result != FV_SUCCESS) return result;
    FvMetricType metrics[] = {eFrame};
    result = FvSDK_EnableMetrics(session, metrics, 1);
    if (result != FV_SUCCESS) return result;
    result = FvSDK_StartSession(session);
    // Some SDK versions start capture when the session is created.
    if (result != FV_SUCCESS && result != FV_SDK_SESSION_IN_PROGRESS) return result;
    return FvSDK_GetPerFrameDataPipe(session, &frames);
}

CT_API int readFrames(char* data, DWORD size) {
    DWORD available = 0, read = 0;
    if (!PeekNamedPipe(frames, nullptr, 0, nullptr, &available, nullptr)) return -1;
    if (!available) return 0;
    if (!ReadFile(frames, data, min(available, size), &read, nullptr)) return -1;
    return static_cast<int>(read);
}

CT_API void closeFrames() {
    if (session) {
        FvSDK_StopSession(session);
        FvSDK_DestroySession(session);
        session = nullptr;
        frames = nullptr;
    }
    if (initialized) FvSDK_Shutdown();
    initialized = false;
}

CT_API int refreshRate() {
    DEVMODEW display = {};
    display.dmSize = sizeof(display);
    return EnumDisplaySettingsW(nullptr, ENUM_CURRENT_SETTINGS, &display)
        ? display.dmDisplayFrequency : 0;
}
