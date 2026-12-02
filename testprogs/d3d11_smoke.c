#define COBJMACROS
#define INITGUID
#include <windows.h>
#include <d3d11.h>
#include <dxgi1_2.h>

#include "common.h"

static const char *feature_level_name(D3D_FEATURE_LEVEL level)
{
    switch (level) {
    case D3D_FEATURE_LEVEL_11_1: return "11_1";
    case D3D_FEATURE_LEVEL_11_0: return "11_0";
    case D3D_FEATURE_LEVEL_10_1: return "10_1";
    case D3D_FEATURE_LEVEL_10_0: return "10_0";
    default: return "other";
    }
}

static void report_wine_version(struct gp_report *rep)
{
    typedef const char *(CDECL *wine_get_version_fn)(void);
    HMODULE ntdll = GetModuleHandleA("ntdll.dll");
    wine_get_version_fn fn = NULL;
    if (ntdll)
        fn = (wine_get_version_fn)(void *)GetProcAddress(ntdll, "wine_get_version");
    gp_report(rep, "wine_version", "%s", fn ? fn() : "not-wine");
}

static HRESULT create_device(IDXGIAdapter1 *adapter, ID3D11Device **device,
                             ID3D11DeviceContext **ctx, D3D_FEATURE_LEVEL *got)
{
    static const D3D_FEATURE_LEVEL with_11_1[] = {D3D_FEATURE_LEVEL_11_1, D3D_FEATURE_LEVEL_11_0,
                                                  D3D_FEATURE_LEVEL_10_1, D3D_FEATURE_LEVEL_10_0};
    HRESULT hr = D3D11CreateDevice((IDXGIAdapter *)adapter, D3D_DRIVER_TYPE_UNKNOWN, NULL, 0,
                                   with_11_1, 4, D3D11_SDK_VERSION, device, got, ctx);
    if (hr == E_INVALIDARG)
        hr = D3D11CreateDevice((IDXGIAdapter *)adapter, D3D_DRIVER_TYPE_UNKNOWN, NULL, 0,
                               with_11_1 + 1, 3, D3D11_SDK_VERSION, device, got, ctx);
    return hr;
}

static HRESULT create_swapchain(IDXGIFactory2 *factory2, ID3D11Device *device, HWND hwnd,
                                const struct gp_options *opt, IDXGISwapChain1 **swapchain,
                                const char **effect_name)
{
    static const DXGI_SWAP_EFFECT effects[] = {DXGI_SWAP_EFFECT_FLIP_DISCARD,
                                               DXGI_SWAP_EFFECT_FLIP_SEQUENTIAL,
                                               DXGI_SWAP_EFFECT_DISCARD};
    static const char *names[] = {"flip_discard", "flip_sequential", "discard"};
    HRESULT hr = E_FAIL;
    int i;
    for (i = 0; i < 3; i++) {
        DXGI_SWAP_CHAIN_DESC1 desc;
        ZeroMemory(&desc, sizeof(desc));
        desc.Width = (UINT)opt->width;
        desc.Height = (UINT)opt->height;
        desc.Format = DXGI_FORMAT_R8G8B8A8_UNORM;
        desc.SampleDesc.Count = 1;
        desc.BufferUsage = DXGI_USAGE_RENDER_TARGET_OUTPUT;
        desc.BufferCount = effects[i] == DXGI_SWAP_EFFECT_DISCARD ? 1 : 2;
        desc.SwapEffect = effects[i];
        hr = IDXGIFactory2_CreateSwapChainForHwnd(factory2, (IUnknown *)device, hwnd, &desc, NULL,
                                                  NULL, swapchain);
        if (SUCCEEDED(hr)) {
            *effect_name = names[i];
            return hr;
        }
    }
    return hr;
}

int main(int argc, char **argv)
{
    struct gp_options opt;
    struct gp_report rep;
    HWND hwnd;
    IDXGIFactory1 *factory = NULL;
    IDXGIFactory2 *factory2 = NULL;
    IDXGIAdapter1 *adapter = NULL;
    DXGI_ADAPTER_DESC1 adesc;
    ID3D11Device *device = NULL;
    ID3D11DeviceContext *ctx = NULL;
    IDXGISwapChain1 *swapchain = NULL;
    ID3D11Texture2D *backbuffer = NULL;
    ID3D11Texture2D *staging = NULL;
    ID3D11RenderTargetView *rtv = NULL;
    D3D11_TEXTURE2D_DESC tdesc;
    D3D11_MAPPED_SUBRESOURCE mapped;
    D3D_FEATURE_LEVEL level = D3D_FEATURE_LEVEL_10_0;
    const char *effect = "none";
    char name[256];
    double start;
    int frame = 0;
    int ok;
    HRESULT hr;

    if (!gp_parse_args(argc, argv, &opt, "gp-d3d11-smoke"))
        return GP_EXIT_USAGE;
    gp_report_open(&rep, opt.report_path);
    gp_report(&rep, "program", "gp-d3d11-smoke");
    gp_report(&rep, "api", "d3d11");
    report_wine_version(&rep);

    hwnd = gp_create_window("gameport D3D11 smoke test", opt.width, opt.height);
    if (!hwnd)
        return gp_finish(&rep, GP_EXIT_WINDOW, "CreateWindowEx failed");

    hr = CreateDXGIFactory1(&IID_IDXGIFactory1, (void **)&factory);
    if (FAILED(hr))
        return gp_finish(&rep, GP_EXIT_FACTORY, "CreateDXGIFactory1 failed");
    hr = IDXGIFactory1_EnumAdapters1(factory, 0, &adapter);
    if (FAILED(hr))
        return gp_finish(&rep, GP_EXIT_FACTORY, "no DXGI adapter");
    IDXGIAdapter1_GetDesc1(adapter, &adesc);
    gp_wide_to_utf8(adesc.Description, name, sizeof(name));
    gp_report(&rep, "adapter", "%s", name);
    gp_report(&rep, "vendor_id", "0x%04x", adesc.VendorId);
    gp_report(&rep, "device_id", "0x%04x", adesc.DeviceId);
    gp_report(&rep, "dedicated_video_memory_mb", "%llu",
              (unsigned long long)(adesc.DedicatedVideoMemory / (1024 * 1024)));

    hr = create_device(adapter, &device, &ctx, &level);
    if (FAILED(hr)) {
        gp_report(&rep, "hresult", "0x%08lx", (unsigned long)hr);
        return gp_finish(&rep, GP_EXIT_DEVICE, "D3D11CreateDevice failed");
    }
    gp_report(&rep, "feature_level", "%s", feature_level_name(level));

    hr = IDXGIFactory1_QueryInterface(factory, &IID_IDXGIFactory2, (void **)&factory2);
    if (FAILED(hr))
        return gp_finish(&rep, GP_EXIT_SWAPCHAIN, "IDXGIFactory2 unavailable");
    hr = create_swapchain(factory2, device, hwnd, &opt, &swapchain, &effect);
    if (FAILED(hr)) {
        gp_report(&rep, "hresult", "0x%08lx", (unsigned long)hr);
        return gp_finish(&rep, GP_EXIT_SWAPCHAIN, "CreateSwapChainForHwnd failed");
    }
    gp_report(&rep, "swap_effect", "%s", effect);

    hr = IDXGISwapChain1_GetBuffer(swapchain, 0, &IID_ID3D11Texture2D, (void **)&backbuffer);
    if (SUCCEEDED(hr))
        hr = ID3D11Device_CreateRenderTargetView(device, (ID3D11Resource *)backbuffer, NULL, &rtv);
    if (FAILED(hr))
        return gp_finish(&rep, GP_EXIT_RENDER, "render target view creation failed");

    ZeroMemory(&tdesc, sizeof(tdesc));
    tdesc.Width = (UINT)opt.width;
    tdesc.Height = (UINT)opt.height;
    tdesc.MipLevels = 1;
    tdesc.ArraySize = 1;
    tdesc.Format = DXGI_FORMAT_R8G8B8A8_UNORM;
    tdesc.SampleDesc.Count = 1;
    tdesc.Usage = D3D11_USAGE_STAGING;
    tdesc.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
    hr = ID3D11Device_CreateTexture2D(device, &tdesc, NULL, &staging);
    if (FAILED(hr))
        return gp_finish(&rep, GP_EXIT_RENDER, "staging texture creation failed");

    start = gp_now_ms();
    for (;;) {
        float color[4];
        int final_frame = frame + 1 >= opt.frames && gp_now_ms() - start >= opt.seconds * 1000.0;
        if (!gp_pump_messages())
            return gp_finish(&rep, GP_EXIT_CLOSED, "window closed before the test finished");
        gp_frame_color(frame, final_frame, color);
        ID3D11DeviceContext_OMSetRenderTargets(ctx, 1, &rtv, NULL);
        ID3D11DeviceContext_ClearRenderTargetView(ctx, rtv, color);
        if (final_frame)
            ID3D11DeviceContext_CopyResource(ctx, (ID3D11Resource *)staging,
                                             (ID3D11Resource *)backbuffer);
        hr = IDXGISwapChain1_Present(swapchain, 1, 0);
        if (FAILED(hr)) {
            gp_report(&rep, "hresult", "0x%08lx", (unsigned long)hr);
            return gp_finish(&rep, GP_EXIT_PRESENT, "Present failed");
        }
        frame++;
        if (final_frame)
            break;
    }
    gp_report(&rep, "frames_presented", "%d", frame);
    gp_report(&rep, "elapsed_ms", "%.0f", gp_now_ms() - start);

    hr = ID3D11DeviceContext_Map(ctx, (ID3D11Resource *)staging, 0, D3D11_MAP_READ, 0, &mapped);
    if (FAILED(hr))
        return gp_finish(&rep, GP_EXIT_READBACK, "Map of staging texture failed");
    {
        const unsigned char *px = (const unsigned char *)mapped.pData +
                                  (size_t)(opt.height / 2) * mapped.RowPitch +
                                  (size_t)(opt.width / 2) * 4;
        gp_report(&rep, "readback_center", "%02x%02x%02x%02x", px[0], px[1], px[2], px[3]);
        ok = gp_pixel_matches(px);
    }
    ID3D11DeviceContext_Unmap(ctx, (ID3D11Resource *)staging, 0);
    gp_report(&rep, "readback_expected", "%02x%02x%02x%02x", GP_EXPECT_R, GP_EXPECT_G, GP_EXPECT_B,
              GP_EXPECT_A);
    gp_report(&rep, "readback_ok", "%d", ok);
    if (!ok)
        return gp_finish(&rep, GP_EXIT_READBACK, "rendered pixel does not match the clear color");

    ID3D11Texture2D_Release(staging);
    ID3D11RenderTargetView_Release(rtv);
    ID3D11Texture2D_Release(backbuffer);
    IDXGISwapChain1_Release(swapchain);
    IDXGIFactory2_Release(factory2);
    ID3D11DeviceContext_Release(ctx);
    ID3D11Device_Release(device);
    IDXGIAdapter1_Release(adapter);
    IDXGIFactory1_Release(factory);
    DestroyWindow(hwnd);
    return gp_finish(&rep, GP_EXIT_PASS, NULL);
}
