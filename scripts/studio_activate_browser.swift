import AppKit

guard CommandLine.arguments.count == 2,
      let pid = pid_t(CommandLine.arguments[1]),
      let browser = NSRunningApplication(processIdentifier: pid) else {
    exit(EXIT_FAILURE)
}

browser.unhide()
guard browser.activate(options: [.activateAllWindows]) else {
    exit(EXIT_FAILURE)
}
