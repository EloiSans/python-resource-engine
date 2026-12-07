/* Try-it console: the explorer's Operations tab (mount_explorer).
   Calls the running API with the visitor's own token; reads by default, changes
   only after "Allow changes". Everything from the API is shown as text.
   Other panels (events.js, explorer.js) use window.ResourceExplorer. */
(function () {
  var C = window.CONSOLE;
  if (!C) return;
  var L = C.labels;
  var api = (C.api || "").replace(/\/$/, "");
  var lang = document.documentElement.lang || "";

  function load(key) { try { return sessionStorage.getItem(key) || ""; } catch (e) { return ""; } }
  function save(key, value) { try { sessionStorage.setItem(key, value); } catch (e) { /* private mode */ } }

  function el(tag, props, children) {
    var node = document.createElement(tag);
    Object.keys(props || {}).forEach(function (k) {
      if (k === "text") node.textContent = props[k];
      else if (k === "className") node.className = props[k];
      else node.setAttribute(k, props[k]);
    });
    (children || []).forEach(function (child) { if (child) node.appendChild(child); });
    return node;
  }

  function settings() {
    var token = el("input", { type: "password", autocomplete: "off", spellcheck: "false",
      placeholder: L.token_hint, "aria-label": L.token });
    token.value = load("re-console-token");
    token.addEventListener("change", function () { save("re-console-token", token.value.trim()); });
    var allow = el("input", { type: "checkbox", "aria-label": L.allow_changes });
    allow.checked = load("re-console-allow") === "1";
    allow.addEventListener("change", function () { save("re-console-allow", allow.checked ? "1" : ""); });
    return el("div", { className: "console-settings" }, [
      el("label", {}, [el("span", { text: L.token }), token]),
      el("label", { className: "inline" }, [allow, el("span", { text: L.allow_changes })]),
    ]);
  }

  function allowed() { return load("re-console-allow") === "1"; }

  function call(method, path, body, headers) {
    var init = { method: method, headers: Object.assign({ "Accept": "application/json" }, headers || {}) };
    var token = load("re-console-token");
    if (token) init.headers["Authorization"] = "Bearer " + token;  // also API keys (rek_...)
    if (lang) init.headers["Accept-Language"] = lang;
    if (body !== undefined) {
      init.headers["Content-Type"] = "application/json";
      init.body = typeof body === "string" ? body : JSON.stringify(body);
    }
    var started = performance.now();
    return fetch(api + path, init).then(function (response) {
      // a file, whatever the OpenAPI document says: offered for download
      if (response.ok && isFile(response)) return fileResult(response, started);
      return response.text().then(function (text) {
        var data = null;
        try { data = JSON.parse(text); } catch (e) { /* not JSON */ }
        return { status: response.status, statusText: response.statusText, ok: response.ok,
          headers: response.headers, text: text, data: data,
          ms: Math.round(performance.now() - started) };
      });
    }, function (error) {
      return { status: 0, statusText: L.unreachable + " (" + error.message + ")", ok: false,
        headers: new Headers(), text: "", data: null, ms: 0 };
    });
  }

  // An answer is a file when it says so (an attachment) or isn't JSON or text.
  function isFile(response) {
    var disposition = (response.headers.get("content-disposition") || "").toLowerCase();
    if (disposition.indexOf("attachment") === 0) return true;
    var type = (response.headers.get("content-type") || "").toLowerCase();
    if (!type || response.status === 204) return false;
    return !/json|^text\/(plain|html)|event-stream/.test(type);
  }

  function fileResult(response, started) {
    return response.blob().then(function (blob) {
      var disposition = response.headers.get("content-disposition") || "";
      var match = /filename\*=UTF-8''([^;]+)|filename="?([^";]+)"?/i.exec(disposition);
      var name = match ? decodeURIComponent(match[1] || match[2]) : "download";
      return { status: response.status, statusText: response.statusText, ok: true,
        headers: response.headers, blob: blob, filename: name,
        ms: Math.round(performance.now() - started) };
    });
  }

  // A file answer (an export, a printout, a document): fetched with the token
  // and offered as a link, never shown as text.
  function fetchFile(method, path, headers) {
    var init = { method: method, headers: Object.assign({}, headers || {}) };
    var token = load("re-console-token");
    if (token) init.headers["Authorization"] = "Bearer " + token;
    if (lang) init.headers["Accept-Language"] = lang;
    var started = performance.now();
    return fetch(api + path, init).then(function (response) {
      var ms = Math.round(performance.now() - started);
      if (!response.ok) {
        return response.text().then(function (text) {
          var data = null;
          try { data = JSON.parse(text); } catch (e) { /* not JSON */ }
          return { status: response.status, statusText: response.statusText, ok: false,
            headers: response.headers, text: text, data: data, ms: ms };
        });
      }
      return fileResult(response, started);
    }, function (error) {
      return { status: 0, statusText: L.unreachable + " (" + error.message + ")", ok: false,
        headers: new Headers(), text: "", data: null, ms: 0 };
    });
  }

  function showFile(target, result) {
    if (!result.blob) { show(target, result); return; }
    target.textContent = "";
    target.appendChild(el("p", { className: "console-status ok",
      text: result.status + " " + result.statusText + " · " + result.ms + " ms" }));
    var link = el("a", { href: URL.createObjectURL(result.blob), download: result.filename,
      className: "console-download", text: L.download + ": " + result.filename +
        " (" + Math.max(1, Math.round(result.blob.size / 1024)) + " KB)" });
    target.appendChild(el("p", {}, [link]));
  }

  // A background export: check it until it is done, then offer the file.
  function followExport(target, location) {
    var path = location.indexOf(api) === 0 ? location.slice(api.length) : location;
    var button = el("button", { type: "button", text: L.export_check });
    var box = el("div", { className: "console-output", "aria-live": "polite" });
    button.addEventListener("click", function () {
      box.textContent = L.sending;
      call("GET", path).then(function (result) {
        if (result.ok && result.data && result.data.status === "done") {
          fetchFile("GET", path + "/content").then(function (file) { showFile(box, file); });
        } else {
          show(box, result);
        }
      });
    });
    target.appendChild(el("p", { className: "console-next" }, [button]));
    target.appendChild(box);
  }

  function show(target, result) {
    if (result.blob) { showFile(target, result); return; }
    target.textContent = "";
    var line = result.status ? result.status + " " + result.statusText + " · " + result.ms + " ms"
      : result.statusText;
    target.appendChild(el("p", { className: "console-status " + (result.ok ? "ok" : "fail"), text: line }));
    var shown = ["content-language", "etag", "dry-run", "dry-run-events", "x-request-id", "retry-after", "location"]
      .filter(function (h) { return result.headers.get(h); })
      .map(function (h) { return h + ": " + result.headers.get(h); });
    if (shown.length) target.appendChild(el("pre", { className: "console-headers", text: shown.join("\n") }));
    var body = result.data !== null ? JSON.stringify(result.data, null, 2) : result.text;
    if (body) target.appendChild(el("pre", { text: body.slice(0, 200000) }));
  }

  // ------------------------------------------------------------ one operation
  // The form of one HTTP operation: parameters, body, Execute, the answer.
  // jump(op): open another operation's row (the allowed transitions).
  function operationForm(resource, op, ops, jump) {
    var form = el("div", { className: "console-form" });
    var output = el("div", { className: "console-output", "aria-live": "polite" });
    var extra = el("div", { className: "console-extra" });
    var inputs = {};
    var bodyField = null;

    // dry_run is the "Try without saving" button, not a field
    var canTry = op.params.some(function (p) { return p.name === "dry_run" && p.in === "query"; });
    op.params.filter(function (p) { return p.name !== "dry_run"; }).forEach(function (p) {
      var input = el("input", { type: "text", "aria-label": p.name, placeholder: p.description || "" });
      if (p.in === "path" && /id$/.test(p.name)) input.value = load("re-console-id-" + resource);
      inputs[p.name] = { param: p, input: input };
      var label = el("label", { className: p.in === "path" ? "required" : "" }, [
        el("span", { text: p.name + " (" + (p.in === "header" ? L.header : p.in) + ")" }), input]);
      form.appendChild(label);
    });
    if (op.body !== null && op.body !== undefined) {
      bodyField = el("textarea", { rows: "8", spellcheck: "false", "aria-label": L.body });
      bodyField.value = JSON.stringify(op.body, null, 2);
      form.appendChild(el("label", { className: "wide" }, [el("span", { text: L.body }), bodyField]));
    }
    if (op.upload) form.appendChild(el("p", { className: "note wide", text: L.upload_note }));
    var reads = op.method === "GET" || op.safe;
    var send = el("button", { type: "button", className: "execute", text: reads ? L.send : L.send_change });
    send.addEventListener("click", function () { submit(); });
    var curl = el("button", { type: "button", className: "secondary", text: L.copy_curl });
    curl.addEventListener("click", function () { copyCurl(); });
    var actions = el("div", { className: "wide" }, [send]);
    if (canTry && !reads) {
      // nothing is saved, so it needs no "Allow changes"
      var tryIt = el("button", { type: "button", className: "secondary", text: L.try_change });
      tryIt.addEventListener("click", function () { submit(true); });
      actions.appendChild(tryIt);
    }
    actions.appendChild(curl);
    if (!reads && !allowed()) actions.appendChild(el("span", { className: "note", text: " " + L.changes_off }));
    form.appendChild(actions);

    // The request the form describes: {target, headers, body}, or null after
    // telling what's missing.
    function request() {
      var path = op.path, query = [], headers = {}, missing = [];
      Object.keys(inputs).forEach(function (name) {
        var item = inputs[name], value = item.input.value.trim();
        if (item.param.in === "path") {
          if (!value) missing.push(name);
          path = path.replace("{" + name + "}", encodeURIComponent(value));
          if (/id$/.test(name) && value) save("re-console-id-" + resource, value);
        } else if (value && item.param.in === "query") {
          query.push(encodeURIComponent(name) + "=" + encodeURIComponent(value));
        } else if (value) headers[name] = value;
      });
      if (missing.length) { output.textContent = L.missing + ": " + missing.join(", "); return null; }
      var body;
      if (bodyField) {
        try { body = JSON.parse(bodyField.value || "null"); } catch (e) {
          output.textContent = L.bad_json + ": " + e.message; return null;
        }
      }
      return { target: path + (query.length ? "?" + query.join("&") : ""), headers: headers, body: body };
    }

    function quote(text) { return "'" + String(text).replace(/'/g, "'\\''") + "'"; }

    // The same request as a curl command; the token stays a variable.
    function copyCurl() {
      var req = request();
      if (!req) return;
      var url = (api || location.origin) + req.target;
      var lines = ["curl -X " + op.method + " " + quote(url)];
      // double quotes: the shell puts the token in ($TOKEN), never the page
      if (load("re-console-token")) lines.push('  -H "Authorization: Bearer $TOKEN"');
      if (lang) lines.push("  -H " + quote("Accept-Language: " + lang));
      Object.keys(req.headers).forEach(function (name) {
        lines.push("  -H " + quote(name + ": " + req.headers[name]));
      });
      if (req.body !== undefined) {
        lines.push("  -H " + quote("Content-Type: application/json"));
        lines.push("  -d " + quote(JSON.stringify(req.body)));
      }
      if (op.download) lines.push("  -OJ");
      var text = lines.join(" \\\n");
      output.textContent = "";
      output.appendChild(el("pre", { className: "curl", text: text }));
      if (navigator.clipboard) {
        navigator.clipboard.writeText(text).then(function () {
          output.appendChild(el("p", { className: "note", text: L.copied }));
        }, function () { /* the text is there to copy by hand */ });
      }
    }

    function submit(dry) {
      if (!dry && op.method !== "GET" && !op.safe && !allowed()) { output.textContent = L.changes_off; return; }
      var req = request();
      if (!req) return;
      var target = req.target, headers = req.headers, body = req.body, path = target.split("?")[0];
      if (dry) target += (target.indexOf("?") < 0 ? "?" : "&") + "dry_run=true";
      output.textContent = L.sending;
      extra.textContent = "";
      if (op.download) {
        fetchFile(op.method, target, headers).then(function (result) {
          showFile(output, result);
          if (result.status === 403 && op.action) explainButton();
        });
        return;
      }
      call(op.method, target, body, headers).then(function (result) {
        show(output, result);
        if (dry) {
          output.insertBefore(el("p", { className: "note", text: L.dry_run_note }), output.firstChild);
          return;  // its record doesn't exist: don't offer its id or next steps
        }
        // a record just created or read: its id fills the next forms
        if (result.ok && result.data && result.data.id !== undefined && result.data.id !== null) {
          save("re-console-id-" + resource, String(result.data.id));
        }
        if (result.status === 403 && op.action) explainButton();
        if (result.status === 202 && result.headers.get("location")) {
          followExport(extra, result.headers.get("location"));
        }
        if (result.ok && op.method === "GET" && /\{[a-z_]*id\}$/.test(op.path)) nextSteps(path);
      });
    }

    function explainButton() {
      var button = el("button", { type: "button", className: "secondary", text: L.why });
      button.addEventListener("click", function () {
        var id = null;
        Object.keys(inputs).forEach(function (n) {
          if (inputs[n].param.in === "path" && inputs[n].input.value) id = inputs[n].input.value;
        });
        var request = { action: op.action };
        if (id !== null) request.entity_id = /^\d+$/.test(id) ? Number(id) : id;
        call("POST", "/authz/explain", request).then(function (result) {
          var box = el("div", { className: "console-output" });
          extra.textContent = ""; extra.appendChild(box);
          if (result.status !== 403) { show(box, result); return; }
          // explaining is for policy editors: show the caller's own view instead
          call("GET", "/authz/me").then(function (me) {
            if (!me.ok || !me.data) { show(box, result); return; }
            var state = (me.data.actions || {})[op.action] || L.not_granted;
            box.appendChild(el("p", { text: L.explain_editors }));
            box.appendChild(el("pre", { text: L.your_roles + ": " + (me.data.roles || []).join(", ") +
              "\n" + op.action + ": " + state }));
          });
        });
      });
      extra.textContent = "";
      extra.appendChild(button);
    }

    function nextSteps(recordPath) {
      var transitions = ops.filter(function (o) { return /\/transitions\/[^/]+$/.test(o.path); });
      if (!transitions.length) return;
      call("GET", recordPath + "/transitions").then(function (result) {
        if (!result.ok || !Array.isArray(result.data)) return;
        var row = el("p", { className: "console-next" }, [el("span", { text: L.next + ": " })]);
        if (!result.data.length) row.appendChild(el("span", { text: L.none }));
        result.data.forEach(function (event) {
          var target = transitions.filter(function (o) {
            return o.path.slice(o.path.lastIndexOf("/") + 1) === event;
          })[0];
          var button = el("button", { type: "button", className: "secondary", text: event });
          button.addEventListener("click", function () { if (target && jump) jump(target); });
          row.appendChild(button);
        });
        extra.appendChild(row);
      });
    }

    return el("div", { className: "try-it" }, [form, output, extra]);
  }

  // ---------------------------------------------------------------- the home page
  function whoAmI(embedded) {
    var output = el("div", { className: "console-output", "aria-live": "polite" });
    var button = el("button", { type: "button", text: L.who_am_i });
    button.addEventListener("click", function () {
      output.textContent = L.sending;
      call("GET", "/authz/me").then(function (result) { show(output, result); });
    });
    return el("details", { className: "console", id: "try-it" }, [
      el("summary", { text: L.who_am_i }),
      el("p", { className: "note", text: L.who_intro }),
      embedded ? null : settings(), button, output,
    ]);
  }

  window.ResourceExplorer = {
    config: C, labels: L, api: api, el: el, load: load, save: save, allowed: allowed,
    settings: settings, call: call, show: show, fetchFile: fetchFile, showFile: showFile,
    operationForm: operationForm, whoAmI: whoAmI, panels: {},
  };
})();
