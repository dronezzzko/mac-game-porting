#define COBJMACROS
#define INITGUID
#include <windows.h>
#include <d3d12.h>
#include <dxgi1_6.h>

#include "common.h"

#define GP_BUFFERS 2

struct gp_d3d12 {
    IDXGIFactory4 *factory;
    IDXGIAdapter1 *adapter;
    ID3D12Device *device;
    ID3D12CommandQueue *queue;
    IDXGISwapChain3 *swapchain;
    ID3D12DescriptorHeap *rtv_heap;
    UINT rtv_increment;
    D3D12_CPU_DESCRIPTOR_HANDLE rtv_base;
    ID3D12Resource *buffers[GP_BUFFERS];
    ID3D12CommandAllocator *allocator;
    ID3D12GraphicsCommandList *list;
    ID3D12Fence *fence;
    HANDLE fence_event;
    UINT64 fence_value;
    ID3D12Resource *readback;
    D3D12_PLACED_SUBRESOURCE_FOOTPRINT footprint;
    UINT64 readback_size;
};

static const char *feature_level_name(D3D_FEATURE_LEVEL level)
{
    switch (level) {
    case D3D_FEATURE_LEVEL_12_1: return "12_1";
    case D3D_FEATURE_LEVEL_12_0: return "12_0";
    case D3D_FEATURE_LEVEL_11_1: return "11_1";
    case D3D_FEATURE_LEVEL_11_0: return "11_0";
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

static void transition(ID3D12GraphicsCommandList *list, ID3D12Resource *res,
                       D3D12_RESOURCE_STATES before, D3D12_RESOURCE_STATES after)
{
    D3D12_RESOURCE_BARRIER barrier;
    ZeroMemory(&barrier, sizeof(barrier));
    barrier.Type = D3D12_RESOURCE_BARRIER_TYPE_TRANSITION;
    barrier.Transition.pResource = res;
    barrier.Transition.Subresource = D3D12_RESOURCE_BARRIER_ALL_SUBRESOURCES;
    barrier.Transition.StateBefore = before;
    barrier.Transition.StateAfter = after;
    ID3D12GraphicsCommandList_ResourceBarrier(list, 1, &barrier);
}

static int wait_for_gpu(struct gp_d3d12 *g)
{
    g->fence_value++;
    if (FAILED(ID3D12CommandQueue_Signal(g->queue, g->fence, g->fence_value)))
        return 0;
    if (ID3D12Fence_GetCompletedValue(g->fence) < g->fence_value) {
        if (FAILED(ID3D12Fence_SetEventOnCompletion(g->fence, g->fence_value, g->fence_event)))
            return 0;
        if (WaitForSingleObject(g->fence_event, 10000) != WAIT_OBJECT_0)
            return 0;
    }
    return 1;
}

static HRESULT pick_adapter(struct gp_d3d12 *g, struct gp_report *rep)
{
    DXGI_ADAPTER_DESC1 desc;
    char name[256];
    UINT i;
    for (i = 0; IDXGIFactory4_EnumAdapters1(g->factory, i, &g->adapter) == S_OK; i++) {
        IDXGIAdapter1_GetDesc1(g->adapter, &desc);
        if (!(desc.Flags & DXGI_ADAPTER_FLAG_SOFTWARE)) {
            gp_wide_to_utf8(desc.Description, name, sizeof(name));
            gp_report(rep, "adapter", "%s", name);
            gp_report(rep, "vendor_id", "0x%04x", desc.VendorId);
            gp_report(rep, "device_id", "0x%04x", desc.DeviceId);
            gp_report(rep, "dedicated_video_memory_mb", "%llu",
                      (unsigned long long)(desc.DedicatedVideoMemory / (1024 * 1024)));
            return S_OK;
        }
        IDXGIAdapter1_Release(g->adapter);
        g->adapter = NULL;
    }
    return DXGI_ERROR_NOT_FOUND;
}

static void report_feature_level(struct gp_d3d12 *g, struct gp_report *rep)
{
    static const D3D_FEATURE_LEVEL levels[] = {D3D_FEATURE_LEVEL_12_1, D3D_FEATURE_LEVEL_12_0,
                                               D3D_FEATURE_LEVEL_11_1, D3D_FEATURE_LEVEL_11_0};
    D3D12_FEATURE_DATA_FEATURE_LEVELS data;
    ZeroMemory(&data, sizeof(data));
    data.NumFeatureLevels = 4;
    data.pFeatureLevelsRequested = levels;
    if (SUCCEEDED(ID3D12Device_CheckFeatureSupport(g->device, D3D12_FEATURE_FEATURE_LEVELS, &data,
                                                   sizeof(data))))
        gp_report(rep, "feature_level", "%s", feature_level_name(data.MaxSupportedFeatureLevel));
    else
        gp_report(rep, "feature_level", "unknown");
}

static HRESULT create_swapchain(struct gp_d3d12 *g, HWND hwnd, const struct gp_options *opt)
{
    DXGI_SWAP_CHAIN_DESC1 desc;
    IDXGISwapChain1 *sc1 = NULL;
    HRESULT hr;
    ZeroMemory(&desc, sizeof(desc));
    desc.Width = (UINT)opt->width;
    desc.Height = (UINT)opt->height;
    desc.Format = DXGI_FORMAT_R8G8B8A8_UNORM;
    desc.SampleDesc.Count = 1;
    desc.BufferUsage = DXGI_USAGE_RENDER_TARGET_OUTPUT;
    desc.BufferCount = GP_BUFFERS;
    desc.SwapEffect = DXGI_SWAP_EFFECT_FLIP_DISCARD;
    hr = IDXGIFactory4_CreateSwapChainForHwnd(g->factory, (IUnknown *)g->queue, hwnd, &desc, NULL,
                                              NULL, &sc1);
    if (FAILED(hr))
        return hr;
    hr = IDXGISwapChain1_QueryInterface(sc1, &IID_IDXGISwapChain3, (void **)&g->swapchain);
    IDXGISwapChain1_Release(sc1);
    return hr;
}

static HRESULT create_targets(struct gp_d3d12 *g)
{
    D3D12_DESCRIPTOR_HEAP_DESC heap;
    HRESULT hr;
    UINT i;
    ZeroMemory(&heap, sizeof(heap));
    heap.Type = D3D12_DESCRIPTOR_HEAP_TYPE_RTV;
    heap.NumDescriptors = GP_BUFFERS;
    hr = ID3D12Device_CreateDescriptorHeap(g->device, &heap, &IID_ID3D12DescriptorHeap,
                                           (void **)&g->rtv_heap);
    if (FAILED(hr))
        return hr;
    g->rtv_increment =
        ID3D12Device_GetDescriptorHandleIncrementSize(g->device, D3D12_DESCRIPTOR_HEAP_TYPE_RTV);
    g->rtv_heap->lpVtbl->GetCPUDescriptorHandleForHeapStart(g->rtv_heap, &g->rtv_base);
    for (i = 0; i < GP_BUFFERS; i++) {
        D3D12_CPU_DESCRIPTOR_HANDLE handle = g->rtv_base;
        hr = IDXGISwapChain3_GetBuffer(g->swapchain, i, &IID_ID3D12Resource,
                                       (void **)&g->buffers[i]);
        if (FAILED(hr))
            return hr;
        handle.ptr += (SIZE_T)i * g->rtv_increment;
        ID3D12Device_CreateRenderTargetView(g->device, g->buffers[i], NULL, handle);
    }
    return S_OK;
}

static HRESULT create_commands(struct gp_d3d12 *g)
{
    HRESULT hr = ID3D12Device_CreateCommandAllocator(g->device, D3D12_COMMAND_LIST_TYPE_DIRECT,
                                                     &IID_ID3D12CommandAllocator,
                                                     (void **)&g->allocator);
    if (SUCCEEDED(hr))
        hr = ID3D12Device_CreateCommandList(g->device, 0, D3D12_COMMAND_LIST_TYPE_DIRECT,
                                            g->allocator, NULL, &IID_ID3D12GraphicsCommandList,
                                            (void **)&g->list);
    if (SUCCEEDED(hr))
        hr = ID3D12GraphicsCommandList_Close(g->list);
    if (SUCCEEDED(hr))
        hr = ID3D12Device_CreateFence(g->device, 0, D3D12_FENCE_FLAG_NONE, &IID_ID3D12Fence,
                                      (void **)&g->fence);
    if (SUCCEEDED(hr)) {
        g->fence_event = CreateEventA(NULL, FALSE, FALSE, NULL);
        if (!g->fence_event)
            hr = E_FAIL;
    }
    return hr;
}

static HRESULT create_readback(struct gp_d3d12 *g, const struct gp_options *opt)
{
    D3D12_RESOURCE_DESC tex;
    D3D12_RESOURCE_DESC buf;
    D3D12_HEAP_PROPERTIES heap;
    ZeroMemory(&tex, sizeof(tex));
    tex.Dimension = D3D12_RESOURCE_DIMENSION_TEXTURE2D;
    tex.Width = (UINT64)opt->width;
    tex.Height = (UINT)opt->height;
    tex.DepthOrArraySize = 1;
    tex.MipLevels = 1;
    tex.Format = DXGI_FORMAT_R8G8B8A8_UNORM;
    tex.SampleDesc.Count = 1;
    ID3D12Device_GetCopyableFootprints(g->device, &tex, 0, 1, 0, &g->footprint, NULL, NULL,
                                       &g->readback_size);
    ZeroMemory(&heap, sizeof(heap));
    heap.Type = D3D12_HEAP_TYPE_READBACK;
    ZeroMemory(&buf, sizeof(buf));
    buf.Dimension = D3D12_RESOURCE_DIMENSION_BUFFER;
    buf.Width = g->readback_size;
    buf.Height = 1;
    buf.DepthOrArraySize = 1;
    buf.MipLevels = 1;
    buf.Format = DXGI_FORMAT_UNKNOWN;
    buf.SampleDesc.Count = 1;
    buf.Layout = D3D12_TEXTURE_LAYOUT_ROW_MAJOR;
    return ID3D12Device_CreateCommittedResource(g->device, &heap, D3D12_HEAP_FLAG_NONE, &buf,
                                                D3D12_RESOURCE_STATE_COPY_DEST, NULL,
                                                &IID_ID3D12Resource, (void **)&g->readback);
}

static HRESULT record_frame(struct gp_d3d12 *g, UINT index, const float color[4], int final_frame)
{
    D3D12_CPU_DESCRIPTOR_HANDLE handle = g->rtv_base;
    HRESULT hr = ID3D12CommandAllocator_Reset(g->allocator);
    if (SUCCEEDED(hr))
        hr = ID3D12GraphicsCommandList_Reset(g->list, g->allocator, NULL);
    if (FAILED(hr))
        return hr;
    handle.ptr += (SIZE_T)index * g->rtv_increment;
    transition(g->list, g->buffers[index], D3D12_RESOURCE_STATE_PRESENT,
               D3D12_RESOURCE_STATE_RENDER_TARGET);
    ID3D12GraphicsCommandList_OMSetRenderTargets(g->list, 1, &handle, FALSE, NULL);
    ID3D12GraphicsCommandList_ClearRenderTargetView(g->list, handle, color, 0, NULL);
    if (final_frame) {
        D3D12_TEXTURE_COPY_LOCATION dst;
        D3D12_TEXTURE_COPY_LOCATION src;
        transition(g->list, g->buffers[index], D3D12_RESOURCE_STATE_RENDER_TARGET,
                   D3D12_RESOURCE_STATE_COPY_SOURCE);
        ZeroMemory(&dst, sizeof(dst));
        dst.pResource = g->readback;
        dst.Type = D3D12_TEXTURE_COPY_TYPE_PLACED_FOOTPRINT;
        dst.PlacedFootprint = g->footprint;
        ZeroMemory(&src, sizeof(src));
        src.pResource = g->buffers[index];
        src.Type = D3D12_TEXTURE_COPY_TYPE_SUBRESOURCE_INDEX;
        src.SubresourceIndex = 0;
        ID3D12GraphicsCommandList_CopyTextureRegion(g->list, &dst, 0, 0, 0, &src, NULL);
        transition(g->list, g->buffers[index], D3D12_RESOURCE_STATE_COPY_SOURCE,
                   D3D12_RESOURCE_STATE_PRESENT);
    } else {
        transition(g->list, g->buffers[index], D3D12_RESOURCE_STATE_RENDER_TARGET,
                   D3D12_RESOURCE_STATE_PRESENT);
    }
    hr = ID3D12GraphicsCommandList_Close(g->list);
    if (SUCCEEDED(hr))
        ID3D12CommandQueue_ExecuteCommandLists(g->queue, 1, (ID3D12CommandList **)&g->list);
    return hr;
}

static int check_readback(struct gp_d3d12 *g, const struct gp_options *opt, struct gp_report *rep)
{
    D3D12_RANGE range;
    unsigned char *data = NULL;
    const unsigned char *px;
    int ok;
    range.Begin = 0;
    range.End = (SIZE_T)g->readback_size;
    if (FAILED(ID3D12Resource_Map(g->readback, 0, &range, (void **)&data)))
        return -1;
    px = data + g->footprint.Offset + (size_t)(opt->height / 2) * g->footprint.Footprint.RowPitch +
         (size_t)(opt->width / 2) * 4;
    gp_report(rep, "readback_center", "%02x%02x%02x%02x", px[0], px[1], px[2], px[3]);
    ok = gp_pixel_matches(px);
    range.End = 0;
    ID3D12Resource_Unmap(g->readback, 0, &range);
    return ok;
}

int main(int argc, char **argv)
{
    struct gp_options opt;
    struct gp_report rep;
    struct gp_d3d12 g;
    D3D12_COMMAND_QUEUE_DESC qdesc;
    HWND hwnd;
    HRESULT hr;
    double start;
    int frame = 0;
    int ok;

    ZeroMemory(&g, sizeof(g));
    if (!gp_parse_args(argc, argv, &opt, "gp-d3d12-smoke"))
        return GP_EXIT_USAGE;
    gp_report_open(&rep, opt.report_path);
    gp_report(&rep, "program", "gp-d3d12-smoke");
    gp_report(&rep, "api", "d3d12");
    report_wine_version(&rep);

    hwnd = gp_create_window("gameport D3D12 smoke test", opt.width, opt.height);
    if (!hwnd)
        return gp_finish(&rep, GP_EXIT_WINDOW, "CreateWindowEx failed");

    hr = CreateDXGIFactory2(0, &IID_IDXGIFactory4, (void **)&g.factory);
    if (FAILED(hr))
        return gp_finish(&rep, GP_EXIT_FACTORY, "CreateDXGIFactory2 failed");
    if (FAILED(pick_adapter(&g, &rep)))
        return gp_finish(&rep, GP_EXIT_FACTORY, "no hardware DXGI adapter");

    hr = D3D12CreateDevice((IUnknown *)g.adapter, D3D_FEATURE_LEVEL_11_0, &IID_ID3D12Device,
                           (void **)&g.device);
    if (FAILED(hr)) {
        gp_report(&rep, "hresult", "0x%08lx", (unsigned long)hr);
        return gp_finish(&rep, GP_EXIT_DEVICE, "D3D12CreateDevice failed");
    }
    report_feature_level(&g, &rep);

    ZeroMemory(&qdesc, sizeof(qdesc));
    qdesc.Type = D3D12_COMMAND_LIST_TYPE_DIRECT;
    hr = ID3D12Device_CreateCommandQueue(g.device, &qdesc, &IID_ID3D12CommandQueue,
                                         (void **)&g.queue);
    if (FAILED(hr))
        return gp_finish(&rep, GP_EXIT_DEVICE, "CreateCommandQueue failed");

    hr = create_swapchain(&g, hwnd, &opt);
    if (FAILED(hr)) {
        gp_report(&rep, "hresult", "0x%08lx", (unsigned long)hr);
        return gp_finish(&rep, GP_EXIT_SWAPCHAIN, "CreateSwapChainForHwnd failed");
    }
    gp_report(&rep, "swap_effect", "flip_discard");

    if (FAILED(create_targets(&g)) || FAILED(create_commands(&g)) ||
        FAILED(create_readback(&g, &opt)))
        return gp_finish(&rep, GP_EXIT_RENDER, "render resource creation failed");

    start = gp_now_ms();
    for (;;) {
        float color[4];
        int final_frame = frame + 1 >= opt.frames && gp_now_ms() - start >= opt.seconds * 1000.0;
        UINT index;
        if (!gp_pump_messages())
            return gp_finish(&rep, GP_EXIT_CLOSED, "window closed before the test finished");
        gp_frame_color(frame, final_frame, color);
        index = IDXGISwapChain3_GetCurrentBackBufferIndex(g.swapchain);
        if (FAILED(record_frame(&g, index, color, final_frame)))
            return gp_finish(&rep, GP_EXIT_RENDER, "command list recording failed");
        hr = IDXGISwapChain3_Present(g.swapchain, 1, 0);
        if (FAILED(hr)) {
            gp_report(&rep, "hresult", "0x%08lx", (unsigned long)hr);
            return gp_finish(&rep, GP_EXIT_PRESENT, "Present failed");
        }
        if (!wait_for_gpu(&g))
            return gp_finish(&rep, GP_EXIT_RENDER, "GPU fence wait failed or timed out");
        frame++;
        if (final_frame)
            break;
    }
    gp_report(&rep, "frames_presented", "%d", frame);
    gp_report(&rep, "elapsed_ms", "%.0f", gp_now_ms() - start);

    ok = check_readback(&g, &opt, &rep);
    gp_report(&rep, "readback_expected", "%02x%02x%02x%02x", GP_EXPECT_R, GP_EXPECT_G, GP_EXPECT_B,
              GP_EXPECT_A);
    gp_report(&rep, "readback_ok", "%d", ok == 1);
    if (ok != 1)
        return gp_finish(&rep, GP_EXIT_READBACK,
                         ok < 0 ? "Map of readback buffer failed"
                                : "rendered pixel does not match the clear color");

    CloseHandle(g.fence_event);
    ID3D12Resource_Release(g.readback);
    ID3D12Fence_Release(g.fence);
    ID3D12GraphicsCommandList_Release(g.list);
    ID3D12CommandAllocator_Release(g.allocator);
    ID3D12Resource_Release(g.buffers[0]);
    ID3D12Resource_Release(g.buffers[1]);
    ID3D12DescriptorHeap_Release(g.rtv_heap);
    IDXGISwapChain3_Release(g.swapchain);
    ID3D12CommandQueue_Release(g.queue);
    ID3D12Device_Release(g.device);
    IDXGIAdapter1_Release(g.adapter);
    IDXGIFactory4_Release(g.factory);
    DestroyWindow(hwnd);
    return gp_finish(&rep, GP_EXIT_PASS, NULL);
}
