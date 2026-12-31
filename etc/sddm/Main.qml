pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic

Rectangle {
    id: root
    color: colors.base
    Style { id: colors }

    // SDDM creates a separate view for each display.
    readonly property real unit: Math.max(0.64, Math.min(width / 1440, height / 1000, 1.6))
    property date now: new Date()
    property bool busy: false
    property bool failed: false
    readonly property string username: users.count ? users.currentText : manual.text.trim()

    function submit() {
        if (busy || !username || sessions.currentIndex < 0 || !password.text)
            return
        failed = false
        busy = true
        sddm.login(username, password.text, sessions.currentIndex)
        password.clear()
    }

    Component.onCompleted: {
        users.currentIndex = userModel.lastIndex >= 0 ? userModel.lastIndex : 0
        const niri = sessions.find("Niri*", Qt.MatchWildcard)
        sessions.currentIndex = niri >= 0 ? niri : Math.max(0, sessionModel.lastIndex)
        if (users.count)
            password.forceActiveFocus()
        else
            manual.forceActiveFocus()
    }

    Connections {
        target: sddm
        function onLoginFailed() {
            root.busy = false
            root.failed = true
            reset.restart()
            password.clear()
            password.forceActiveFocus()
        }
    }
    Timer { id: reset; interval: 1500; onTriggered: root.failed = false }
    Timer { interval: 1000; repeat: true; running: true; onTriggered: root.now = new Date() }

    Image {
        anchors.fill: parent
        source: "background.png"
        fillMode: Image.PreserveAspectCrop
    }
    Rectangle { anchors.fill: parent; color: "#59000000" }

    Text {
        anchors.centerIn: parent
        anchors.verticalCenterOffset: -185 * root.unit
        font.family: colors.family
        font.pixelSize: 29 * root.unit
        font.weight: Font.Medium
        color: colors.text
        text: root.now.toLocaleDateString(Qt.locale("zh_CN"), "M月d日  dddd")
    }
    Text {
        anchors.centerIn: parent
        anchors.verticalCenterOffset: -48 * root.unit
        font.family: "Noto Sans"
        font.weight: Font.Light
        font.pixelSize: 171 * root.unit
        color: colors.bright
        text: Qt.formatTime(root.now, "HH:mm")
    }

    TextField {
        id: password
        objectName: "password"
        anchors.centerIn: parent
        anchors.verticalCenterOffset: 110 * root.unit
        width: 300 * root.unit
        height: 52 * root.unit
        horizontalAlignment: TextInput.AlignHCenter
        verticalAlignment: TextInput.AlignVCenter
        font.family: colors.family
        font.pixelSize: 20 * root.unit
        echoMode: TextInput.Password
        passwordMaskDelay: 0
        passwordCharacter: "●"
        readOnly: root.busy
        color: colors.bright
        // Qt hides centered placeholders on focus, including login errors.
        Text {
            anchors.centerIn: parent
            visible: !password.length && !password.preeditText
            font: password.font
            color: root.failed ? colors.danger : colors.text
            text: !sessions.count ? "未找到桌面会话" : root.busy ? "正在登录…"
                : root.failed ? "登录失败，请重试" : "输入密码登录"
        }
        opacity: text || root.busy || root.failed || hovered ? 1 : 0.63
        Behavior on opacity { NumberAnimation { duration: 180 } }
        background: Rectangle {
            radius: colors.rounding * root.unit
            color: Qt.alpha(colors.base, 0.5)
            border.width: Math.max(1, Math.round(2 * root.unit))
            border.color: root.failed ? colors.danger : root.busy ? colors.accent : Qt.alpha(colors.text, 0.25)
            Behavior on border.color { ColorAnimation { duration: 120 } }
        }
        onTextEdited: root.failed = false
        onAccepted: root.submit()
        Keys.onEscapePressed: clear()
    }
    Text {
        anchors.top: password.bottom
        anchors.topMargin: 12 * root.unit
        anchors.horizontalCenter: parent.horizontalCenter
        visible: keyboard.capsLock
        font.family: colors.family
        font.pixelSize: 16 * root.unit
        color: colors.text
        text: "大写锁定已开启"
    }

    component Selector: ComboBox {
        id: selector
        height: 42 * root.unit
        width: Math.min(245 * root.unit, Math.max(96 * root.unit, label.implicitWidth + 42 * root.unit))
        textRole: "name"
        enabled: !root.busy
        font.family: colors.family
        font.pixelSize: 19 * root.unit
        palette.window: colors.surface
        palette.text: colors.text
        palette.buttonText: colors.text
        palette.highlight: colors.accent
        palette.highlightedText: colors.base
        palette.mid: colors.surface
        indicator: null
        contentItem: Text {
            id: label
            text: selector.currentText + "  ﹀"
            font: selector.font
            color: colors.text
            elide: Text.ElideRight
            verticalAlignment: Text.AlignVCenter
            horizontalAlignment: Text.AlignHCenter
        }
        background: Rectangle {
            radius: colors.rounding
            color: selector.hovered || selector.visualFocus || selector.down ? "#35ffffff" : "transparent"
        }
        popup.width: Math.max(selector.width, 225 * root.unit)
        onActivated: {
            password.clear()
            root.failed = false
            password.forceActiveFocus()
        }
    }

    Row {
        id: choices
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 36 * root.unit
        spacing: 8 * root.unit
        Selector {
            id: users
            objectName: "users"
            model: userModel
            visible: count > 0
        }
        TextField {
            id: manual
            visible: !users.count
            width: 160 * root.unit
            height: 42 * root.unit
            placeholderText: "用户名"
            color: colors.text
            placeholderTextColor: colors.text
            background: Rectangle { color: "#60202020"; radius: colors.rounding }
            onAccepted: password.forceActiveFocus()
        }
        Rectangle {
            width: 1; height: 18 * root.unit
            anchors.verticalCenter: parent.verticalCenter
            color: "#66ffffff"
        }
        Selector {
            id: sessions
            objectName: "sessions"
            model: sessionModel
        }
    }

    component ActionButton: Button {
        id: action
        enabled: !root.busy
        width: 68 * root.unit
        height: choices.height
        font.family: colors.family
        font.pixelSize: 17 * root.unit
        contentItem: Text {
            text: action.text
            font: action.font
            color: colors.text
            verticalAlignment: Text.AlignVCenter
            horizontalAlignment: Text.AlignHCenter
        }
        background: Rectangle {
            radius: colors.rounding
            color: action.hovered || action.visualFocus ? "#35ffffff" : "transparent"
        }
    }
    Row {
        anchors.right: parent.right
        anchors.rightMargin: 36 * root.unit
        anchors.verticalCenter: choices.verticalCenter
        ActionButton { text: "重启"; visible: sddm.canReboot; onClicked: sddm.reboot() }
        ActionButton { text: "关机"; visible: sddm.canPowerOff; onClicked: sddm.powerOff() }
    }
}
