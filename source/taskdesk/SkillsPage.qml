import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// Skills: search what the AI knows how to do, open or change your own skills, make a new one.
Item {
    id: skp
    function openWizard(n) { panel.openWizard(n) }   // n: test pictures only, open at step n with an example filled in
    function showYours() { panel.src = "yours" }       // test pictures only: just your own skills
    ScrollView {
        anchors.fill: parent; anchors.margins: 18; clip: true
        contentWidth: availableWidth
        ColumnLayout {
            width: parent.width; spacing: 14
            PageTitle { title: "Skills"; sub: "Ready-made ways of doing a kind of request. The AI picks one by its name, its line and its trigger words." }
            SkillsPanel {
                id: panel
                Layout.fillWidth: true; Layout.maximumWidth: 860
            }
            Item { implicitHeight: 8 }
        }
    }
}
