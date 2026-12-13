import QtQuick
import Quickshell.Io

// Omarchy shell plugin (kind: service). On load it installs a theme-set hook and
// applies the current theme once, so GTK3/GTK4 applications match the desktop.
//
// NOTE: the QML shell itself is NOT runtime-tested (see README "Verification").
// The generator behind it is; this file is deliberately thin and uses only
// QtQuick + Quickshell.Io, no host Bar/Shell internals and no `shell` object.
Item {
  id: root

  // Injected by the service loader for first-party plugins; unused here.
  property var shell: null

  readonly property string pluginDir: String(Qt.resolvedUrl("bridge.sh"))
    .replace(/^file:\/\//, "")
    .replace(/bridge\.sh$/, "")
    .replace(/%20/g, " ")

  property string lastOutput: ""
  property int lastExit: 0

  function run(command) {
    if (worker.running)
      return false
    worker.command = ["bash", root.pluginDir + "bridge.sh", command]
    worker.running = true
    return true
  }

  function apply() {
    return root.run("install")
  }

  Process {
    id: worker
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: root.lastOutput = text
    }
    onExited: function (exitCode) {
      root.lastExit = exitCode
      if (exitCode !== 0)
        console.warn("gtk-bridge: bridge.sh exited " + exitCode + ": " + root.lastOutput)
    }
  }

  Component.onCompleted: root.apply()

  ShellIpc {
    target: "gtk-bridge"

    function apply(): string {
      root.apply()
      return "applying"
    }

    function status(): string {
      return JSON.stringify({
        exit: root.lastExit,
        output: root.lastOutput
      })
    }
  }
}
