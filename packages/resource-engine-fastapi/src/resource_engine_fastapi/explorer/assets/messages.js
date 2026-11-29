/* OUTBOX and DLQ: what operators ask when an event didn't arrive.
   R.messages.outbox() lists the messages not sent yet (the relay keeps
   retrying them); R.messages.deadLetters() the ones consumers gave up on.
   "Send again" puts an outbox message back in the queue: consumers that
   already handled it skip it, so only the ones that failed run it again. */
(function () {
  var R = window.ResourceExplorer;
  if (!R || !R.config.messages) return;
  var L = R.labels, el = R.el, M = R.config.messages;

  function when(iso) { return iso ? iso.replace("T", " ").slice(0, 19) : "—"; }
  function cell(text, className) { return el("td", { text: text, className: className || "" }); }
  function table(headers, rows) {
    var head = el("tr", {}, headers.map(function (h) { return el("th", { text: h }); }));
    return el("div", { className: "table-wrap" }, [
      el("table", {}, [el("thead", {}, [head]), el("tbody", {}, rows)])]);
  }

  function sendAgain(id, output, reload) {
    if (!R.allowed()) { output.textContent = L.changes_off; return; }
    output.textContent = L.sending;
    R.call("POST", M.send_again.replace("{id}", encodeURIComponent(id))).then(function (result) {
      if (!result.ok) { R.show(output, result); return; }
      output.textContent = "";
      output.appendChild(el("p", { className: "console-status ok", text: L.sent_again }));
      reload();
    });
  }

  function panel(load, render) {
    var list = el("div", {});
    var output = el("div", { className: "console-output", "aria-live": "polite" });
    var refresh = el("button", { type: "button", className: "execute", text: L.refresh });
    function reload() {
      list.textContent = L.sending;
      R.call("GET", load).then(function (result) {
        list.textContent = "";
        if (!result.ok || !Array.isArray(result.data)) { R.show(list, result); return; }
        render(list, result.data, output, reload);
      });
    }
    refresh.addEventListener("click", reload);
    reload();
    return el("div", { className: "try-it" }, [refresh, list, output]);
  }

  function outbox() {
    return panel(M.outbox, function (list, records, output, reload) {
      if (!records.length) { list.appendChild(el("p", { className: "note", text: L.outbox_empty })); return; }
      list.appendChild(table([L.when, L.event, L.attempts, L.error, ""], records.map(function (r) {
        var again = el("button", { type: "button", className: "secondary", text: L.send_again });
        again.addEventListener("click", function () { sendAgain(r.id, output, reload); });
        return el("tr", {}, [
          cell(when(r.created_at)),
          el("td", {}, [el("code", { text: r.type + " v" + r.schema_version }),
            el("div", { className: "note", text: r.id })]),
          cell(String(r.attempts), r.attempts ? "outcome-failed" : ""),
          cell(r.last_error || ""),
          el("td", { className: "actions" }, [again]),
        ]);
      })));
    });
  }

  function deadLetters() {
    return panel(M.dead_letters, function (list, letters, output, reload) {
      if (!letters.length) { list.appendChild(el("p", { className: "note", text: L.no_dead_letters })); return; }
      list.appendChild(table([L.when, L.event, L.consumer, L.error, ""], letters.map(function (d) {
        var action = d.in_outbox
          ? el("button", { type: "button", className: "secondary", text: L.send_again })
          : el("span", { className: "note", text: L.not_in_outbox });
        if (d.in_outbox) action.addEventListener("click", function () { sendAgain(d.message_id, output, reload); });
        return el("tr", {}, [
          cell(when(d.at)),
          el("td", {}, [el("code", { text: d.event_type }), el("div", { className: "note", text: d.message_id })]),
          cell(d.consumer),
          cell(d.error || "", "outcome-failed"),
          el("td", { className: "actions" }, [action]),
        ]);
      })));
    });
  }

  R.messages = { outbox: outbox, deadLetters: deadLetters };
})();
