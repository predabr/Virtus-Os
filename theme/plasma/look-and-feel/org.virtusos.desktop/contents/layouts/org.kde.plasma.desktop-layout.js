// Virtus OS Plasma 6 Desktop Layout:
// Minimalist dark top bar (workspaces on left, clean centered clock, discrete CPU/RAM + tray)
// + centered floating pill dock at the bottom with fullscreen app grid (GNOME-style search)

var desktopsArray = desktopsForActivity(currentActivity());
for (var i = 0; i < desktopsArray.length; i++) {
    var desk = desktopsArray[i];
    desk.wallpaperPlugin = "org.kde.image";
    desk.currentConfigGroup = ["Wallpaper", "org.kde.image", "General"];
    desk.writeConfig("Image", "file:///usr/share/wallpapers/VirtusNeon/contents/images/1920x1080.png");
}

// 1. Minimalist Top Bar (Clean — no generic corner logo)
var topBar = new Panel();
topBar.location = "top";
topBar.height = 28;
topBar.floating = false;

var pager = topBar.addWidget("org.kde.plasma.pager");
pager.currentConfigGroup = ["General"];
pager.writeConfig("displayedText", 0);
pager.writeConfig("showWindowIcons", false);
pager.writeConfig("showOnlyCurrentScreen", true);

topBar.addWidget("org.kde.plasma.panelspacer");

var clock = topBar.addWidget("org.kde.plasma.digitalclock");
clock.currentConfigGroup = ["Appearance"];
clock.writeConfig("boldText", false);
clock.writeConfig("autoFontAndSize", false);
clock.writeConfig("fontFamily", "Inter");
clock.writeConfig("fontSize", 10);
clock.writeConfig("fontWeight", 400);
clock.writeConfig("showDate", true);
clock.writeConfig("dateDisplayFormat", "BesideTime");
clock.writeConfig("dateFormat", "custom");
clock.writeConfig("customDateFormat", "d 'de' MMM");
clock.writeConfig("use24hFormat", 2);

topBar.addWidget("org.kde.plasma.panelspacer");

// Discrete CPU & RAM monitors + System Tray
topBar.addWidget("org.kde.plasma.systemmonitor.cpu");
topBar.addWidget("org.kde.plasma.systemmonitor.memory");
topBar.addWidget("org.kde.plasma.systemtray");

// 2. Floating Centered Bottom Pill Dock (GNOME-like App Grid + Key Apps)
var dock = new Panel();
dock.location = "bottom";
dock.height = 54;
dock.floating = true;
dock.lengthMode = "fit";
dock.alignment = "center";
dock.hiding = "dodgewindows";

var appGrid = dock.addWidget("org.kde.plasma.kickerdash");
appGrid.currentConfigGroup = ["General"];
appGrid.writeConfig("icon", "view-app-grid-symbolic");
appGrid.writeConfig("useExtraRunners", true);

var tasks = dock.addWidget("org.kde.plasma.icontasks");
tasks.currentConfigGroup = ["General"];
tasks.writeConfig("launchers", [
    "applications:brave-browser.desktop",
    "applications:virtus-store.desktop",
    "applications:virtus-hub.desktop",
    "applications:org.kde.dolphin.desktop",
    "applications:org.kde.konsole.desktop",
    "applications:systemsettings.desktop"
]);
tasks.writeConfig("groupingStrategy", 1);
tasks.writeConfig("indicateAudioStreams", true);

dock.addWidget("org.kde.plasma.trash");
