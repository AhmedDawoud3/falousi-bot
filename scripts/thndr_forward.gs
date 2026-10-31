// Forwards new Thndr mail to Falousi. Runs in your own Google account, so the app never gets Gmail access.
// Setup: paste into script.google.com, set INBOUND_URL and INBOUND_SECRET in Script Properties,
// add a time trigger every few minutes for forwardThndrMail, and authorize it once.
// Switch this on only after Gate G1b: until then the endpoint answers 503 and the mail stays unsent.

function forwardThndrMail() {
  var properties = PropertiesService.getScriptProperties();
  var url = properties.getProperty("INBOUND_URL");
  var secret = properties.getProperty("INBOUND_SECRET");
  var labelName = "falousi-sent";
  var label = GmailApp.getUserLabelByName(labelName) || GmailApp.createLabel(labelName);
  var query = "from:(no-reply@system.thndr.app OR no-reply@mail.thndr.app) -label:" + labelName + " newer_than:7d";

  GmailApp.search(query, 0, 20).forEach(function (thread) {
    var delivered = true;
    thread.getMessages().forEach(function (message) {
      var response = UrlFetchApp.fetch(url, {
        method: "post",
        contentType: "application/json",
        headers: { "X-Inbound-Secret": secret },
        muteHttpExceptions: true,
        payload: JSON.stringify({
          id: message.getId(),
          from: message.getFrom(),
          subject: message.getSubject(),
          body: message.getPlainBody(),
          authentication_results: message.getHeader("Authentication-Results"),
        }),
      });
      if (response.getResponseCode() !== 200) delivered = false;
    });
    if (delivered) thread.addLabel(label);
  });
}
