import QtQuick
import QtTest

Item {
    width: 1366
    height: 768
    QtObject {
        id: sddm
        property bool canReboot: true
        property bool canPowerOff: true
        property int calls: 0
        signal loginFailed()
        function login(user, password, session) {
            checks.compare(user, "tester")
            checks.compare(password, "abc")
            checks.compare(session, 1)
            calls++
        }
    }
    QtObject { id: keyboard; property bool capsLock: false }
    ListModel {
        id: userModel
        property int lastIndex: 1
        ListElement { name: "other" }
        ListElement { name: "tester" }
    }
    ListModel {
        id: sessionModel
        property int lastIndex: 0
        ListElement { name: "Xfce" }
        ListElement { name: "Niri" }
    }

    Main { id: greeter; anchors.fill: parent }
    TestCase {
        id: checks
        name: "Login"
        when: windowShown
        function test_login() {
            const input = findChild(greeter, "password")
            const sessions = findChild(greeter, "sessions")
            compare(greeter.username, "tester")
            compare(sessions.currentIndex, 1)
            compare(input.echoMode, TextInput.Password)
            verify(input.activeFocus)
            keyClick(Qt.Key_Return)
            compare(sddm.calls, 0)
            keyClick(Qt.Key_A)
            keyClick(Qt.Key_B)
            keyClick(Qt.Key_C)
            keyClick(Qt.Key_Return)
            compare(sddm.calls, 1)
            verify(greeter.busy)
            compare(input.text, "")
            sddm.loginFailed()
            verify(greeter.failed)
            verify(!greeter.busy)
            tryCompare(greeter, "failed", false, 2500)
            keyClick(Qt.Key_A)
            sessions.currentIndex = 0
            sessions.activated(0)
            compare(input.text, "")
            verify(input.activeFocus)
        }
    }
}
