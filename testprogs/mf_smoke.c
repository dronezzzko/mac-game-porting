#define COBJMACROS
#define INITGUID
#include <windows.h>
#include <mfapi.h>
#include <mfidl.h>
#include <mftransform.h>
#include <stdio.h>

enum mf_exit {
    MF_EXIT_PASS = 0,
    MF_EXIT_USAGE = 2,
    MF_EXIT_STARTUP = 20,
    MF_EXIT_NO_H264 = 21,
    MF_EXIT_NO_AAC = 22
};

static void print_name(IMFActivate *activate, const char *label)
{
    WCHAR *name = NULL;
    UINT32 length = 0;
    char utf8[512];
    if (FAILED(IMFActivate_GetAllocatedString(activate, &MFT_FRIENDLY_NAME_Attribute, &name, &length)))
        return;
    if (WideCharToMultiByte(CP_UTF8, 0, name, -1, utf8, sizeof(utf8), NULL, NULL))
        printf("%s_decoder_name=%s\n", label, utf8);
    CoTaskMemFree(name);
}

static int probe_decoder(const GUID *category, const GUID *major, const GUID *subtype,
                         const char *label)
{
    MFT_REGISTER_TYPE_INFO input;
    IMFActivate **activates = NULL;
    IMFTransform *transform = NULL;
    UINT32 count = 0;
    UINT32 i;
    HRESULT hr;
    int ok = 0;

    input.guidMajorType = *major;
    input.guidSubtype = *subtype;
    hr = MFTEnumEx(*category, MFT_ENUM_FLAG_SYNCMFT | MFT_ENUM_FLAG_ASYNCMFT |
                       MFT_ENUM_FLAG_HARDWARE | MFT_ENUM_FLAG_SORTANDFILTER,
                   &input, NULL, &activates, &count);
    printf("%s_enum_hresult=0x%08lx\n", label, (unsigned long)hr);
    printf("%s_decoders=%u\n", label, FAILED(hr) ? 0u : count);
    if (FAILED(hr) || count == 0)
        return 0;
    print_name(activates[0], label);
    hr = IMFActivate_ActivateObject(activates[0], &IID_IMFTransform, (void **)&transform);
    printf("%s_activate_hresult=0x%08lx\n", label, (unsigned long)hr);
    if (SUCCEEDED(hr)) {
        ok = 1;
        IMFTransform_Release(transform);
    }
    for (i = 0; i < count; i++)
        IMFActivate_Release(activates[i]);
    CoTaskMemFree(activates);
    return ok;
}

int main(int argc, char **argv)
{
    DWORD start;
    int h264;
    int aac;
    HRESULT hr;

    (void)argv;
    if (argc > 1) {
        fprintf(stderr, "usage: gp-mf-smoke\n");
        return MF_EXIT_USAGE;
    }
    printf("program=gp-mf-smoke\n");
    start = GetTickCount();
    CoInitializeEx(NULL, COINIT_MULTITHREADED);
    hr = MFStartup(MF_VERSION, MFSTARTUP_FULL);
    printf("mfstartup_hresult=0x%08lx\n", (unsigned long)hr);
    if (FAILED(hr)) {
        printf("result=fail\n");
        return MF_EXIT_STARTUP;
    }
    h264 = probe_decoder(&MFT_CATEGORY_VIDEO_DECODER, &MFMediaType_Video, &MFVideoFormat_H264,
                         "h264");
    aac = probe_decoder(&MFT_CATEGORY_AUDIO_DECODER, &MFMediaType_Audio, &MFAudioFormat_AAC,
                        "aac");
    MFShutdown();
    CoUninitialize();
    printf("elapsed_ms=%lu\n", (unsigned long)(GetTickCount() - start));
    printf("result=%s\n", h264 && aac ? "pass" : "fail");
    fflush(stdout);
    if (!h264)
        return MF_EXIT_NO_H264;
    if (!aac)
        return MF_EXIT_NO_AAC;
    return MF_EXIT_PASS;
}
