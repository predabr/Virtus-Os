import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import SddmComponents 2.0

Rectangle {
    id: root
    width: Screen.width
    height: Screen.height
    color: "#0F0E1F"

    property string errorText: ""
    property date currentNow: new Date()

    Timer {
        interval: 1000
        running: true
        repeat: true
        onTriggered: root.currentNow = new Date()
    }

    Connections {
        target: sddm
        function onLoginFailed() {
            root.errorText = "Senha incorreta. Tente novamente."
            passwordField.text = ""
            passwordField.focus = true
        }
        function onLoginSucceeded() {
            root.errorText = ""
        }
    }

    Image {
        anchors.fill: parent
        source: config.background ? config.background : "background.png"
        fillMode: Image.PreserveAspectCrop
    }

    Rectangle {
        anchors.fill: parent
        color: "#6E0F0E1F"
    }

    // Top Bar minimalista estilo LordOS
    Rectangle {
        id: topBar
        anchors.top: parent.top
        anchors.left: parent.left
        anchors.right: parent.right
        height: 36
        color: "#CC0F0E1F"

        Rectangle {
            anchors.bottom: parent.bottom
            anchors.left: parent.left
            anchors.right: parent.right
            height: 1
            color: "#26244A"
        }

        Text {
            anchors.verticalCenter: parent.verticalCenter
            anchors.left: parent.left
            anchors.leftMargin: 16
            text: "Virtus OS"
            color: "#D6D3F0"
            font.pixelSize: 12
            font.weight: Font.DemiBold
        }

        Text {
            anchors.centerIn: parent
            text: Qt.formatDateTime(root.currentNow, "dd/MM • HH:mm")
            color: "#F4F2FF"
            font.pixelSize: 12.5
            font.weight: Font.Medium
        }

        Row {
            anchors.verticalCenter: parent.verticalCenter
            anchors.right: parent.right
            anchors.rightMargin: 14
            spacing: 8

            ComboBox {
                id: sessionBox
                width: 170
                height: 26
                model: sessionModel
                textRole: "name"
                currentIndex: sessionModel.lastIndex
                background: Rectangle {
                    radius: 7
                    color: "#1B1A36"
                    border.color: "#2A2850"
                    border.width: 1
                }
                contentItem: Text {
                    leftPadding: 10
                    rightPadding: 22
                    text: sessionBox.displayText
                    color: "#D6D3F0"
                    font.pixelSize: 11.5
                    verticalAlignment: Text.AlignVCenter
                    elide: Text.ElideRight
                }
            }

            Button {
                width: 82
                height: 26
                text: "Reiniciar"
                onClicked: sddm.reboot()
                background: Rectangle {
                    radius: 7
                    color: parent.hovered ? "#24224A" : "#1B1A36"
                    border.color: "#2A2850"
                    border.width: 1
                }
                contentItem: Text {
                    text: parent.text
                    color: "#D6D3F0"
                    font.pixelSize: 11.5
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                }
            }

            Button {
                width: 82
                height: 26
                text: "Desligar"
                onClicked: sddm.powerOff()
                background: Rectangle {
                    radius: 7
                    color: parent.hovered ? "#3A1418" : "#1B1A36"
                    border.color: parent.hovered ? "#FF6B6B" : "#2A2850"
                    border.width: 1
                }
                contentItem: Text {
                    text: parent.text
                    color: parent.hovered ? "#FFC0C0" : "#D6D3F0"
                    font.pixelSize: 11.5
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                }
            }
        }
    }

    // Card central Frosted Cosmic-Indigo
    Rectangle {
        anchors.centerIn: parent
        width: 392
        height: 416
        radius: 20
        color: "#EB171630"
        border.color: "#2A2850"
        border.width: 1

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: 28
            spacing: 12

            Row {
                spacing: 7
                Rectangle { width: 11; height: 11; radius: 5.5; color: "#FF5F56" }
                Rectangle { width: 11; height: 11; radius: 5.5; color: "#FFBD2E" }
                Rectangle { width: 11; height: 11; radius: 5.5; color: "#27C93F" }
            }

            Image {
                id: brandLogo
                source: "/usr/share/icons/hicolor/256x256/apps/virtus-os.png"
                sourceSize.width: 68
                sourceSize.height: 68
                width: 68
                height: 68
                fillMode: Image.PreserveAspectFit
                Layout.alignment: Qt.AlignHCenter
                onStatusChanged: {
                    if (status === Image.Error && source !== "/usr/share/icons/hicolor/scalable/apps/virtus-os.svg") {
                        source = "/usr/share/icons/hicolor/scalable/apps/virtus-os.svg"
                    }
                }
            }

            Text {
                text: "Virtus OS"
                color: "#F4F2FF"
                font.pixelSize: 22
                font.bold: true
                Layout.alignment: Qt.AlignHCenter
            }

            Text {
                text: "Entre na sua sessão para jogar e criar"
                color: "#A9A5CF"
                font.pixelSize: 12.5
                Layout.alignment: Qt.AlignHCenter
            }

            ComboBox {
                id: userBox
                Layout.fillWidth: true
                Layout.preferredHeight: 40
                model: userModel
                textRole: "name"
                currentIndex: userModel.lastIndex
                background: Rectangle {
                    radius: 10
                    color: "#131228"
                    border.color: userBox.activeFocus ? "#6E4BFF" : "#2A2850"
                    border.width: 1
                }
                contentItem: Text {
                    leftPadding: 12
                    rightPadding: 24
                    text: userBox.displayText
                    color: "#F4F2FF"
                    font.pixelSize: 13.5
                    verticalAlignment: Text.AlignVCenter
                    elide: Text.ElideRight
                }
            }

            TextField {
                id: passwordField
                Layout.fillWidth: true
                Layout.preferredHeight: 42
                placeholderText: "Digite sua senha"
                placeholderTextColor: "#A9A5CF"
                color: "#F4F2FF"
                font.pixelSize: 13.5
                echoMode: TextInput.Password
                focus: true
                leftPadding: 12
                rightPadding: 12
                background: Rectangle {
                    radius: 10
                    color: "#131228"
                    border.color: passwordField.activeFocus ? "#6E4BFF" : "#2A2850"
                    border.width: passwordField.activeFocus ? 1.5 : 1
                }
                Keys.onReturnPressed: {
                    root.errorText = ""
                    sddm.login(userBox.currentText, passwordField.text, sessionBox.currentIndex)
                }
            }

            Text {
                visible: root.errorText.length > 0
                text: root.errorText
                color: "#FFC0C0"
                font.pixelSize: 12
                Layout.alignment: Qt.AlignHCenter
            }

            Button {
                id: loginBtn
                text: "Entrar"
                Layout.fillWidth: true
                Layout.preferredHeight: 42
                Layout.topMargin: 4
                onClicked: {
                    root.errorText = ""
                    sddm.login(userBox.currentText, passwordField.text, sessionBox.currentIndex)
                }
                background: Rectangle {
                    radius: 10
                    color: loginBtn.pressed ? "#4F35CC" : (loginBtn.hovered ? "#5B3FE0" : "#6E4BFF")
                    border.color: "#B9A8FF"
                    border.width: 1
                }
                contentItem: Text {
                    text: parent.text
                    color: "#FFFFFF"
                    font.pixelSize: 14
                    font.bold: true
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                }
            }
        }
    }
}
