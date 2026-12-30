"""Native Cadence window. Only the bundled player can control the ad filter."""

import json
from pathlib import Path

import AppKit as Mac
import Foundation as NS
import objc
import WebKit as Web

from adfilter import AD_HOSTS


EXPORT_TYPES = {
    "audio/mpeg": ".mp3",
    "audio/mp3": ".mp3",
    "audio/mp4": ".m4a",
    "audio/x-m4a": ".m4a",
    "audio/wav": ".wav",
    "audio/x-wav": ".wav",
    "audio/flac": ".flac",
    "audio/x-flac": ".flac",
    "audio/x-matroska": ".mka",
    "audio/matroska": ".mka",
}


def export_filename(name, mime):
    """Keep the audio format and discard any path or control characters."""
    path = Path(str(name or "").replace("\\", "/"))
    suffix = path.suffix.lower()
    if suffix not in EXPORT_TYPES.values():
        suffix = EXPORT_TYPES.get(str(mime).lower())
        if not suffix:
            return None
    stem = "".join(c for c in path.stem if c.isprintable() and c != ":").strip(" .")
    return (stem or "Cadence") + suffix


def menu_bar():
    bar = Mac.NSMenu.alloc().init()
    for title, items in (
        ("Cadence", [("About Cadence", "orderFrontStandardAboutPanel:", ""),
                     ("Hide Cadence", "hide:", "h"), ("Quit Cadence", "terminate:", "q")]),
        ("Edit", [("Undo", "undo:", "z"), ("Redo", "redo:", "Z"),
                  ("Cut", "cut:", "x"), ("Copy", "copy:", "c"),
                  ("Paste", "paste:", "v"), ("Select All", "selectAll:", "a")]),
        ("Window", [("Minimize", "performMiniaturize:", "m"),
                    ("Close", "performClose:", "w")]),
    ):
        menu = Mac.NSMenu.alloc().initWithTitle_(title)
        for label, action, key in items:
            menu.addItemWithTitle_action_keyEquivalent_(label, action, key)
        bar.addItemWithTitle_action_keyEquivalent_(title, None, "").setSubmenu_(menu)
    return bar


def dialog(title, text):
    alert = Mac.NSAlert.alloc().init()
    alert.setMessageText_(title)
    alert.setInformativeText_(text)
    return alert


class CadenceWindow(NS.NSObject):
    @objc.python_method
    def present(self, origin):
        self.origin = origin
        self.rules = None
        self.enabled = True
        screen = Mac.NSScreen.mainScreen().visibleFrame().size
        rect = NS.NSMakeRect(0, 0, min(1360, screen.width - 40), min(850, screen.height - 60))
        style = (Mac.NSWindowStyleMaskTitled | Mac.NSWindowStyleMaskClosable |
                 Mac.NSWindowStyleMaskMiniaturizable | Mac.NSWindowStyleMaskResizable)
        self.window = Mac.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            rect, style, Mac.NSBackingStoreBuffered, False
        )
        self.window.setTitle_("Cadence")
        self.window.setAppearance_(Mac.NSAppearance.appearanceNamed_(Mac.NSAppearanceNameDarkAqua))
        self.window.setMinSize_(NS.NSMakeSize(720, 520))
        self.window.setReleasedWhenClosed_(False)
        self.window.center()
        self.window.setFrameAutosaveName_("CadencePlayerWindow")

        config = Web.WKWebViewConfiguration.alloc().init()
        config.setMediaTypesRequiringUserActionForPlayback_(Web.WKAudiovisualMediaTypeNone)
        self.controller = config.userContentController()
        self.controller.addScriptMessageHandler_name_(self, "cadenceFilter")
        self.web = Web.WKWebView.alloc().initWithFrame_configuration_(rect, config)
        self.web.setUIDelegate_(self)
        self.web.setNavigationDelegate_(self)
        self.window.setContentView_(self.web)
        self.window.makeKeyAndOrderFront_(None)
        self.window.makeFirstResponder_(self.web)
        # Use the same domain list as the link importer. WebKit does not expose a count.
        rules = [{"trigger": {"url-filter": ".*", "if-domain": ["*" + host for host in AD_HOSTS]},
                  "action": {"type": "block"}}]
        store = Web.WKContentRuleListStore.defaultStore()
        store.compileContentRuleListForIdentifier_encodedContentRuleList_completionHandler_(
            "CadenceAdHosts", json.dumps(rules), self.install_rules
        )
        self.web.loadRequest_(NS.NSURLRequest.requestWithURL_(NS.NSURL.URLWithString_(origin + "/")))

    @objc.python_method
    def install_rules(self, rules, error):
        if rules is not None:
            self.rules = rules
            if self.enabled:
                self.controller.addContentRuleList_(rules)

    def userContentController_didReceiveScriptMessage_(self, controller, message):
        if not message.frameInfo().isMainFrame() or str(self.web.URL()) != self.origin + "/":
            return
        enabled = bool(message.body())
        if enabled != self.enabled and self.rules is not None:
            if enabled:
                self.controller.addContentRuleList_(self.rules)
            else:
                self.controller.removeContentRuleList_(self.rules)
        self.enabled = enabled

    def applicationShouldTerminateAfterLastWindowClosed_(self, application):
        return True

    def applicationShouldHandleReopen_hasVisibleWindows_(self, application, visible):
        self.window.makeKeyAndOrderFront_(None)
        return True

    def webView_decidePolicyForNavigationAction_decisionHandler_(self, view, action, decide):
        target = action.targetFrame()
        url = action.request().URL()
        href = str(url.absoluteString()) if url else ""
        if action.shouldPerformDownload() and href.startswith("blob:" + self.origin + "/"):
            decide(Web.WKNavigationActionPolicyDownload)
        elif target is not None and (not target.isMainFrame() or href == self.origin + "/"):
            decide(Web.WKNavigationActionPolicyAllow)
        else:
            decide(Web.WKNavigationActionPolicyCancel)
            if action.navigationType() == Web.WKNavigationTypeLinkActivated and href.startswith("https://"):
                Mac.NSWorkspace.sharedWorkspace().openURL_(url)

    def webView_navigationAction_didBecomeDownload_(self, view, action, download):
        download.setDelegate_(self)

    def download_decideDestinationUsingResponse_suggestedFilename_completionHandler_(
        self, download, response, name, done
    ):
        filename = export_filename(name, response.MIMEType())
        if not filename:
            done(None)
            return
        suffix = Path(filename).suffix
        panel = Mac.NSSavePanel.savePanel()
        panel.setAllowedFileTypes_([suffix[1:]])
        panel.setAllowsOtherFileTypes_(False)
        panel.setNameFieldStringValue_(filename)
        while panel.runModal() == Mac.NSModalResponseOK:
            target = Path(str(panel.URL().path()))
            if target.suffix.lower() != suffix:
                dialog("Check the file extension", f"Use {suffix} for this export.").runModal()
            elif target.exists() or target.is_symlink():
                dialog("File already exists", "Choose another name for your audio file.").runModal()
            else:
                done(panel.URL())
                return
        done(None)

    def webView_runOpenPanelWithParameters_initiatedByFrame_completionHandler_(
        self, view, options, frame, done
    ):
        if not frame.isMainFrame():
            done(None)
            return
        panel = Mac.NSOpenPanel.openPanel()
        folders = hasattr(options, "allowsDirectories") and options.allowsDirectories()
        panel.setCanChooseDirectories_(folders)
        panel.setCanChooseFiles_(not folders)
        panel.setAllowsMultipleSelection_(options.allowsMultipleSelection())
        done(panel.URLs() if panel.runModal() == Mac.NSModalResponseOK else None)

    def webView_runJavaScriptConfirmPanelWithMessage_initiatedByFrame_completionHandler_(
        self, view, text, frame, done
    ):
        if not frame.isMainFrame():
            done(False)
            return
        alert = dialog("Cadence", text)
        alert.addButtonWithTitle_("OK")
        alert.addButtonWithTitle_("Cancel")
        done(alert.runModal() == Mac.NSAlertFirstButtonReturn)


def show_window(origin):
    app = Mac.NSApplication.sharedApplication()
    app.setActivationPolicy_(Mac.NSApplicationActivationPolicyRegular)
    app.setMainMenu_(menu_bar())
    delegate = CadenceWindow.alloc().init()
    app.setDelegate_(delegate)
    delegate.present(origin)
    app.activateIgnoringOtherApps_(True)
    app.run()
