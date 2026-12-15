/* MSG: a message another system sends, by hand. R.consume(consumer, item)
   is the body of a MSG row in the "consumed" section: what the message is,
   its handlers and schema, a dry run with the consumer's own rules (no
   handler runs), and running the consumer (it needs the consumers:run
   permission, "Allow changes" and typing the message's type). */
(function () {
  var R = window.ResourceExplorer;
  if (!R || !R.config.consume) return;
  var L = R.labels, el = R.el, P = R.config.consume;
  var me = null;  // what the caller may do: {check, run}, asked once per token

  function permissions() {
    if (!me) {
      me = R.call("GET", P.me).then(function (result) {
        return result.ok && result.data ? result.data : { check: false, run: false };
      });
    }
    return me;
  }
  window.addEventListener("re-token", function () { me = null; });

  function errorsTable(details) {
    var head = el("tr", {}, [L.field, L.message].map(function (h) { return el("th", { text: h }); }));
    var rows = details.map(function (d) {
      var path = Array.isArray(d.loc) ? d.loc.join(".") : String(d.loc || "");
      return el("tr", {}, [el("td", {}, [el("code", { text: path || "—" })]), el("td", { text: d.msg })]);
    });
    return el("div", { className: "table-wrap" }, [
      el("table", {}, [el("thead", {}, [head]), el("tbody", {}, rows)])]);
  }

  function form(consumer, item) {
    var payload = el("textarea", { rows: "8", spellcheck: "false", "aria-label": L.payload });
    payload.value = JSON.stringify(item.example || {}, null, 2);
    var confirm = el("input", { type: "text", spellcheck: "false", "aria-label": L.confirm_message,
      placeholder: item.type });
    var output = el("div", { className: "console-output", "aria-live": "polite" });
    var check = el("button", { type: "button", className: "secondary", text: L.check_message });
    var run = el("button", { type: "button", className: "execute", text: L.run_consumer, hidden: true });
    var confirmLabel = el("label", { className: "required", hidden: true }, [
      el("span", { text: L.confirm_message }), confirm]);

    function body() {
      try {
        return { consumer: consumer.name, type: item.type, version: item.version,
          payload: JSON.parse(payload.value || "{}") };
      } catch (e) {
        output.textContent = L.bad_json + ": " + e.message;
        return null;
      }
    }

    check.addEventListener("click", function () {
      var request = body();
      if (!request) return;
      output.textContent = L.sending;
      R.call("POST", P.dry_run, request).then(function (result) {
        output.textContent = "";
        if (!result.ok || !result.data) { R.show(output, result); return; }
        var data = result.data;
        if (data.note) output.appendChild(el("p", { className: "note", text: data.note }));
        if (data.ok) {
          output.appendChild(el("p", { className: "console-status ok", text: L.consumer_accepts }));
          output.appendChild(el("pre", { text: JSON.stringify(data.value, null, 2) }));
          return;
        }
        output.appendChild(el("p", { className: "console-status fail",
          text: L.consumer_rejects + " (" + data.error.code + ")" }));
        if (Array.isArray(data.error.details)) output.appendChild(errorsTable(data.error.details));
      });
    });

    run.addEventListener("click", function () {
      if (!R.allowed()) { output.textContent = L.changes_off; return; }
      if (confirm.value.trim() !== item.type) {
        output.textContent = L.confirm_message_needed.replace("{type}", item.type);
        return;
      }
      var request = body();
      if (!request) return;
      output.textContent = L.sending;
      R.call("POST", P.run, request).then(function (result) {
        output.textContent = "";
        if (!result.ok || !result.data) { R.show(output, result); return; }
        var data = result.data;
        var settled = data.outcome === "ack" || data.outcome === "duplicate";
        output.appendChild(el("p", { className: "console-status " + (settled ? "ok" : "fail"),
          text: (L["outcome_" + data.outcome] || data.outcome) + " · " +
            Math.round(data.seconds * 1000) + " ms" }));
        if (data.error) output.appendChild(el("pre", { text: data.error }));
        if (data.details && Array.isArray(data.details.details)) {
          output.appendChild(errorsTable(data.details.details));
        }
        confirm.value = "";
      });
    });

    var actions = el("div", { className: "wide" }, [check, run]);
    var note = el("span", { className: "note" });
    actions.appendChild(note);
    if (!P.run) note.textContent = " " + L.run_off;
    else {
      permissions().then(function (allowed) {
        if (!allowed.run) { note.textContent = " " + L.run_not_allowed; return; }
        run.hidden = false;
        confirmLabel.hidden = false;
        if (!R.allowed()) note.textContent = " " + L.changes_off;
      });
    }

    var about = [];
    if (item.description) about.push(el("p", { text: item.description }));
    about.push(el("p", { className: "note" }, [
      el("span", { text: L.handled_by + ": " }),
      el("code", { text: (item.handlers || []).join(", ") || "—" }),
      item.version ? el("span", { text: " · v" + item.version }) : null,
    ]));
    if (item.schema) {
      about.push(el("details", {}, [el("summary", { text: L.payload_schema }),
        el("pre", { text: JSON.stringify(item.schema, null, 2) })]));
    }
    return el("div", { className: "try-it" }, [
      el("div", {}, about),
      el("div", { className: "console-form" }, [
        confirmLabel,
        el("label", { className: "wide" }, [el("span", { text: L.payload }), payload]),
        actions,
      ]),
      el("p", { className: "note", text: L.consume_note }),
      output,
    ]);
  }

  R.consume = form;
})();
