// Two helpers shared by the demo page and the results page.

/** Make an element. `attrs.on` holds event listeners; children can be nodes or strings.
 *  Text always goes in as text (never innerHTML), so nothing the model or a trial
 *  record says can turn into markup. */
export function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value === false || value == null) continue;
    if (key === "on") for (const [name, fn] of Object.entries(value)) node.addEventListener(name, fn);
    else if (key === "class") node.className = value;
    else node.setAttribute(key, value === true ? "" : value);
  }
  node.append(...children.flat().filter((child) => child != null && child !== false));
  return node;
}

/** GET when there is no body, POST when there is one. Errors carry the server's own wording. */
export async function api(path, body) {
  const response = await fetch(path, body === undefined ? {} : {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify(body),
  });
  const data = await response.json().catch(() => ({}));
  if (response.ok) return data;
  const message = data.error || (typeof data.detail === "string" ? data.detail
    : response.status === 429 ? "Too many requests. Wait a moment and try again."
    : "That request was not accepted.");
  throw Object.assign(new Error(message), {status: response.status});
}
