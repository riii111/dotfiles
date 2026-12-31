import Carbon
import Cocoa

let abc = "com.apple.keylayout.ABC"
let mixed = "io.github.riii111.inputmethod.MeltypeOffline.Japanese"

func id(_ source: TISInputSource) -> String? {
    guard let p = TISGetInputSourceProperty(source, kTISPropertyInputSourceID) else { return nil }
    return Unmanaged<AnyObject>.fromOpaque(p).takeUnretainedValue() as? String
}

func inRex() -> Bool {
    NSWorkspace.shared.frontmostApplication?.bundleIdentifier == "com.superlogical.rex"
}

guard inRex(), CommandLine.arguments.count == 2 else { exit(1) }
let current = id(TISCopyCurrentKeyboardInputSource().takeRetainedValue())
let target: String
switch CommandLine.arguments[1] {
case "normal":
    print(current == mixed ? "mixed" : "abc")
    target = abc
case "abc":
    target = abc
case "mixed":
    guard !IsSecureEventInputEnabled() else { exit(1) }
    target = mixed
default:
    exit(2)
}
if current == target { exit(0) }
let sources = TISCreateInputSourceList(nil, false).takeRetainedValue() as! [TISInputSource]
guard let source = sources.first(where: { id($0) == target }), inRex() else { exit(1) }
// Avoid macism's temporary-window fallback, which changes focus during a pane switch.
if target == abc {
    exit(TISSelectInputSource(source) == noErr ? 0 : 1)
}
exit(selectInFocusedApp(source) ? 0 : 1)
