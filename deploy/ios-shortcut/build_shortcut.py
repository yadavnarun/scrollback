"""Build the Scrollback share-sheet Shortcut: asks for the address and a token on import, then POSTs what you share."""
import plistlib, sys, uuid
OBJ = "￼"
A, B, C = (str(uuid.uuid4()).upper() for _ in range(3))
def tok(s, atts=None):
    return {"Value": {"string": s, "attachmentsByRange": atts or {}}, "WFSerializationType": "WFTextTokenString"}
def out(u, name="Text"):
    return {"Type": "ActionOutput", "OutputUUID": u, "OutputName": name}
actions = [
    {"WFWorkflowActionIdentifier": "is.workflow.actions.gettext",
     "WFWorkflowActionParameters": {"UUID": A, "WFTextActionText": "https://"}},
    {"WFWorkflowActionIdentifier": "is.workflow.actions.gettext",
     "WFWorkflowActionParameters": {"UUID": B, "WFTextActionText": "sbp_"}},
    {"WFWorkflowActionIdentifier": "is.workflow.actions.downloadurl",
     "WFWorkflowActionParameters": {
        "UUID": C,
        "WFURL": tok(f"{OBJ}/api/reels", {"{0, 1}": out(A)}),
        "WFHTTPMethod": "POST",
        "ShowHeaders": True,
        "WFHTTPHeaders": {"Value": {"WFDictionaryFieldValueItems": [
            {"WFItemType": 0, "WFKey": tok("Authorization"), "WFValue": tok(f"Bearer {OBJ}", {"{7, 1}": out(B)})}]},
            "WFSerializationType": "WFDictionaryFieldValue"},
        "WFHTTPBodyType": "JSON",
        "WFJSONValues": {"Value": {"WFDictionaryFieldValueItems": [
            {"WFItemType": 0, "WFKey": tok("text"), "WFValue": tok(OBJ, {"{0, 1}": {"Type": "ExtensionInput"}})}]},
            "WFSerializationType": "WFDictionaryFieldValue"},
     }},
    {"WFWorkflowActionIdentifier": "is.workflow.actions.notification",
     "WFWorkflowActionParameters": {"WFNotificationActionTitle": "Scrollback", "WFNotificationActionBody": "Saved. It'll be ready in a minute.",
                                    "WFNotificationActionSound": False}},
]
wf = {
    "WFWorkflowClientVersion": "2607.0.2", "WFWorkflowMinimumClientVersion": 900, "WFWorkflowMinimumClientVersionString": "900",
    "WFWorkflowIcon": {"WFWorkflowIconStartColor": 4282601983, "WFWorkflowIconGlyphNumber": 61440},
    "WFWorkflowTypes": ["ActionExtension"],
    "WFWorkflowInputContentItemClasses": ["WFURLContentItem", "WFStringContentItem", "WFSafariWebPageContentItem"],
    "WFWorkflowHasShortcutInputVariables": True,
    "WFWorkflowNoInputBehavior": {"Name": "WFWorkflowNoInputBehaviorGetClipboard", "Parameters": {}},
    "WFWorkflowOutputContentItemClasses": [],
    "WFWorkflowImportQuestions": [
        {"ActionIndex": 0, "Category": "Parameter", "ParameterKey": "WFTextActionText", "DefaultValue": "https://",
         "Text": "Your Scrollback address: the one you open it at, e.g. https://scrollback.example.ts.net"},
        {"ActionIndex": 1, "Category": "Parameter", "ParameterKey": "WFTextActionText", "DefaultValue": "sbp_",
         "Text": "An access token: in Scrollback open Settings › Account › Access tokens, make one, and paste it here"},
    ],
    "WFWorkflowActions": actions,
}
plistlib.dump(wf, open(sys.argv[1], "wb"), fmt=plistlib.FMT_BINARY)
