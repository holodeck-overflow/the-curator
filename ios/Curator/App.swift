import AVFoundation
import UIKit

/// The Curator for iPhone and iPad: the same Python curator and player page as on the desktop, run on the device.
@main
final class AppDelegate: UIResponder, UIApplicationDelegate {
    func application(_ app: UIApplication, didFinishLaunchingWithOptions options: [UIApplication.LaunchOptionsKey: Any]?) -> Bool {
        // sound that carries on with the screen off or the ring switch on silent, like any music app
        try? AVAudioSession.sharedInstance().setCategory(.playback, mode: .default)
        let files = FileManager.default
        let data = files.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0].appendingPathComponent("Curator", isDirectory: true)
        var music = files.urls(for: .documentDirectory, in: .userDomainMask)[0].appendingPathComponent("Library", isDirectory: true)
        try? files.createDirectory(at: data, withIntermediateDirectories: true)
        try? files.createDirectory(at: music, withIntermediateDirectories: true)
        var skip = URLResourceValues()
        skip.isExcludedFromBackup = true                 // songs can be downloaded again: they'd fill iCloud
        try? music.setResourceValues(skip)
        CuratorStart(data.path, music.path, UIDevice.current.name)
        return true
    }

    func application(_ app: UIApplication, configurationForConnecting session: UISceneSession, options: UIScene.ConnectionOptions) -> UISceneConfiguration {
        let c = UISceneConfiguration(name: nil, sessionRole: session.role)
        c.delegateClass = SceneDelegate.self
        return c
    }
}

final class SceneDelegate: UIResponder, UIWindowSceneDelegate {
    var window: UIWindow?

    func scene(_ scene: UIScene, willConnectTo session: UISceneSession, options: UIScene.ConnectionOptions) {
        guard let scene = scene as? UIWindowScene else { return }
        let w = UIWindow(windowScene: scene)
        w.overrideUserInterfaceStyle = .dark
        w.rootViewController = PlayerController()
        w.makeKeyAndVisible()
        window = w
    }

    func sceneDidBecomeActive(_ scene: UIScene) {
        (window?.rootViewController as? PlayerController)?.cameBack()
    }
}
