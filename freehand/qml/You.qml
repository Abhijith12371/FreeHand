import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Sheet {
    id: page
    property var app
    title: "About you"
    Theme { id: c }
    Text { text: "Freehand uses this to fill in forms, so it doesn't have to ask you each time."; color: c.soft; font.family: c.text; font.pixelSize: 16; wrapMode: Text.WordWrap; Layout.fillWidth: true }
    Row2 {
        label: "Resume"
        RowLayout {
            spacing: 10
            Field { Layout.fillWidth: true; text: page.app.settings.resume_path; placeholderText: "Used without asking when a form wants your resume"; onEditingFinished: page.app.put("resume_path", text) }
            Btn { text: "Choose"; onClicked: page.app.pickResume() }
        }
    }
    Row2 {
        label: "Your details"
        hint: "Name, email, phone, city, the jobs you want, years of experience, notice period, expected salary, profile links. No passwords or ID numbers."
        ScrollView {
            Layout.fillWidth: true; Layout.preferredHeight: 230
            TextArea {
                id: about
                text: page.app.settings.about_me; wrapMode: TextEdit.Wrap; textFormat: TextEdit.PlainText; selectByMouse: true
                color: c.ink; selectionColor: c.blue; selectedTextColor: c.white; font.family: c.text; font.pixelSize: 15; padding: 14
                onActiveFocusChanged: if (!activeFocus) page.app.put("about_me", text)
                onTextChanged: later.restart()
                Timer { id: later; interval: 900; onTriggered: page.app.put("about_me", about.text) }
                background: Rectangle { radius: 12; color: c.fill; border.width: about.activeFocus ? 2 : 1; border.color: about.activeFocus ? c.violet : c.rule }
            }
        }
    }
}
