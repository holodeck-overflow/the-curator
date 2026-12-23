#import "PythonHost.h"
#import <Python/Python.h>

static BOOL running = NO;

static BOOL check(PyStatus status, NSString *what) {
    if (!PyStatus_Exception(status)) return YES;
    NSLog(@"Curator: %@: %s", what, status.err_msg ?: "unknown");
    return NO;
}

static void host(void) {
    NSString *home = [NSBundle.mainBundle.resourcePath stringByAppendingPathComponent:@"python"];
    PyPreConfig pre;
    PyConfig config;
    PyPreConfig_InitIsolatedConfig(&pre);
    pre.utf8_mode = 1;
    if (!check(Py_PreInitialize(&pre), @"Python wouldn't prepare")) return;
    PyConfig_InitIsolatedConfig(&config);
    config.buffered_stdio = 0;
    config.write_bytecode = 0;                  // the app's own folder can't be changed
    config.install_signal_handlers = 1;         // among them: a closed connection (SIGPIPE) is an error, not the end of the app
    wchar_t *w = Py_DecodeLocale(home.UTF8String, NULL);
    BOOL ok = check(PyConfig_SetString(&config, &config.home, w), @"Python's home")
        && check(PyConfig_Read(&config), @"Python's settings") && check(Py_InitializeFromConfig(&config), @"Python wouldn't start");
    PyMem_RawFree(w);
    PyConfig_Clear(&config);
    if (!ok) return;
    PyRun_SimpleString(
        "import os, site, sys\n"
        "root = os.environ['CURATOR_BUNDLE']\n"
        "site.addsitedir(os.path.join(root, 'app_packages'))\n"
        "sys.path.insert(0, os.path.join(root, 'app'))\n"
        "import ios_main\n"
        "ios_main.start()\n");
    running = YES;
    PyEval_SaveThread();                        // let the curator's own threads run
    while (YES) [NSThread sleepForTimeInterval:3600];
}

void CuratorStart(NSString *data, NSString *music, NSString *device) {
    setenv("CURATOR_BUNDLE", NSBundle.mainBundle.resourcePath.UTF8String, 1);
    setenv("CURATOR_IOS_DATA", data.UTF8String, 1);
    setenv("CURATOR_IOS_MUSIC", music.UTF8String, 1);
    setenv("CURATOR_DEVICE", device.UTF8String, 1);
    setenv("HOME", data.UTF8String, 1);
    signal(SIGPIPE, SIG_IGN);
    NSThread *t = [[NSThread alloc] initWithBlock:^{ host(); }];
    t.name = @"curator-python";
    t.stackSize = 8 * 1024 * 1024;
    [t start];
}

void CuratorWake(void) {
    if (!running) return;
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
        PyGILState_STATE s = PyGILState_Ensure();
        PyRun_SimpleString("import ios_main\nios_main.wake()\n");
        PyGILState_Release(s);
    });
}
