/* "Authorize": signing in with the application's OpenID Connect provider
   (authorization code with PKCE, a public client), instead of pasting a
   token. The token goes where the console reads it (this tab only) and is
   renewed with the refresh token while the page is open.
   R.ready resolves once a sign-in coming back from the provider is done;
   R.auth.box() is the button, or who is signed in. */
(function () {
  var R = window.ResourceExplorer;
  if (!R) return;
  if (!R.config.oidc) { R.ready = Promise.resolve(); return; }
  var O = R.config.oidc, L = R.labels, el = R.el;
  var KEY = "re-oidc", FLOW = "re-oidc-flow";
  var lang = document.documentElement.lang || "";

  function b64url(bytes) {
    var text = "";
    bytes.forEach(function (b) { text += String.fromCharCode(b); });
    return btoa(text).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  }
  function random(size) {
    var bytes = new Uint8Array(size);
    crypto.getRandomValues(bytes);
    return b64url(bytes);
  }
  function sha256(text) {
    return crypto.subtle.digest("SHA-256", new TextEncoder().encode(text)).then(function (hash) {
      return b64url(new Uint8Array(hash));
    });
  }
  function read(key) {
    try { return JSON.parse(sessionStorage.getItem(key) || "null"); } catch (e) { return null; }
  }
  function write(key, value) {
    try {
      if (value === null) sessionStorage.removeItem(key);
      else sessionStorage.setItem(key, JSON.stringify(value));
    } catch (e) { /* private mode */ }
  }

  var discovery = null;
  function discover() {
    if (!discovery) {
      discovery = fetch(O.issuer.replace(/\/$/, "") + "/.well-known/openid-configuration")
        .then(function (response) { return response.json(); });
    }
    return discovery;
  }
  function redirectUri() { return location.origin + location.pathname; }

  function tokenRequest(params) {
    return discover().then(function (d) {
      return fetch(d.token_endpoint, { method: "POST",
        headers: { "Content-Type": "application/x-www-form-urlencoded" },
        body: new URLSearchParams(params) });
    }).then(function (response) {
      return response.json().then(function (data) {
        if (!response.ok) throw new Error(data.error_description || data.error || response.status);
        return data;
      });
    });
  }

  function signIn() {
    var verifier = random(48), state = random(16);
    write(FLOW, { verifier: verifier, state: state, back: location.search + location.hash });
    Promise.all([discover(), sha256(verifier)]).then(function (both) {
      var query = new URLSearchParams({
        response_type: "code", client_id: O.client_id, redirect_uri: redirectUri(),
        scope: O.scope, state: state, code_challenge: both[1], code_challenge_method: "S256",
      });
      if (lang) query.set("ui_locales", lang);
      location.assign(both[0].authorization_endpoint + "?" + query);
    }, function (error) { R.authError = L.sign_in_failed + " (" + error.message + ")"; redraw(); });
  }

  var timer = null;
  function store(tokens) {
    R.save("re-console-token", tokens.access_token);
    var previous = read(KEY) || {};
    write(KEY, {
      refresh: tokens.refresh_token || previous.refresh,
      id_token: tokens.id_token || previous.id_token,
      expires: Date.now() + (tokens.expires_in || 300) * 1000,
    });
    schedule();
    window.dispatchEvent(new Event("re-token"));
  }
  function schedule() {
    clearTimeout(timer);
    var state = read(KEY);
    if (!state || !state.refresh) return;
    timer = setTimeout(renew, Math.max(5000, state.expires - Date.now() - 30000));
  }
  function renew() {
    var state = read(KEY);
    if (!state) return;
    tokenRequest({ grant_type: "refresh_token", refresh_token: state.refresh,
      client_id: O.client_id }).then(store, function () { forget(); redraw(); });
  }
  function forget() {
    write(KEY, null);
    R.save("re-console-token", "");
    window.dispatchEvent(new Event("re-token"));
  }
  function signOut() {
    var state = read(KEY);
    forget();
    discover().then(function (d) {
      if (d.end_session_endpoint && state && state.id_token) {
        var query = new URLSearchParams({ client_id: O.client_id, id_token_hint: state.id_token,
          post_logout_redirect_uri: redirectUri() + location.search + location.hash });
        location.assign(d.end_session_endpoint + "?" + query);
      } else {
        redraw();
      }
    }, redraw);
  }

  // back from the provider: ?code=...&state=...
  function callback() {
    var params = new URLSearchParams(location.search);
    if (!params.get("code") && !params.get("error")) return Promise.resolve();
    var flow = read(FLOW);
    write(FLOW, null);
    history.replaceState(null, "", location.pathname + (flow ? flow.back : ""));
    if (params.get("error") || !flow || flow.state !== params.get("state")) {
      R.authError = L.sign_in_failed + (params.get("error_description") ?
        " (" + params.get("error_description") + ")" : "");
      return Promise.resolve();
    }
    return tokenRequest({ grant_type: "authorization_code", code: params.get("code"),
      redirect_uri: redirectUri(), client_id: O.client_id, code_verifier: flow.verifier })
      .then(store, function (error) { R.authError = L.sign_in_failed + " (" + error.message + ")"; });
  }

  function claims() {
    var token = R.load("re-console-token");
    try {
      return JSON.parse(decodeURIComponent(escape(atob(
        token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/")))));
    } catch (e) { return null; }
  }

  var holder = null;
  function redraw() { if (holder) fill(holder); }
  function fill(target) {
    target.textContent = "";
    var who = read(KEY) ? claims() : null;
    if (who) {
      target.appendChild(el("span", { className: "who",
        text: L.signed_in_as.replace("{name}", who.preferred_username || who.email || who.sub) }));
      var out = el("button", { type: "button", className: "secondary", text: L.sign_out });
      out.addEventListener("click", signOut);
      target.appendChild(out);
    } else {
      var button = el("button", { type: "button", className: "execute authorize", text: L.authorize });
      button.addEventListener("click", signIn);
      target.appendChild(button);
      target.appendChild(el("span", { className: "note", text: " " + L.authorize_note }));
    }
    if (R.authError) target.appendChild(el("p", { className: "console-status fail", text: R.authError }));
  }
  function box() {
    holder = el("div", { className: "signin" });
    fill(holder);
    return holder;
  }

  R.auth = { box: box };
  R.ready = callback().then(schedule);
})();
