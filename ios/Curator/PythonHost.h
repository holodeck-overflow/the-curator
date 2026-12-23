// Runs the shared Python curator (server.py) inside the app.
#import <Foundation/Foundation.h>

NS_ASSUME_NONNULL_BEGIN
/// Starts Python on a thread of its own and hands over to ios_main.start(). Returns at once; call it once.
void CuratorStart(NSString *data, NSString *music, NSString *device);
/// iOS closes an app's listening sockets while it sleeps: check, and listen again if so.
void CuratorWake(void);
NS_ASSUME_NONNULL_END
