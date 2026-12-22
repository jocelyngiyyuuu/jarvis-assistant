const HOST_NAME = 'local.jarvis.tab_bridge';
let port = null;
let retryTimer = null;

async function handleRequest(request) {
  const requestId = request?.request_id;
  if (typeof requestId !== 'string' || !/^[a-f0-9]{32}$/.test(requestId))
    return;
  try {
    if (request.action === 'list') {
      const tabs = await chrome.tabs.query({});
      port?.postMessage({request_id: requestId, ok: true, tabs: tabs.map(tab => ({
        id: tab.id,
        window_id: tab.windowId,
        title: tab.title || '',
        url: tab.url || tab.pendingUrl || '',
      }))});
      return;
    }
    if (request.action === 'close') {
      const expected = request.tab;
      if (!expected || !Number.isInteger(expected.id) ||
          !Number.isInteger(expected.window_id) ||
          typeof expected.url !== 'string' || typeof expected.title !== 'string')
        throw new Error('invalid_tab_identity');
      const tab = await chrome.tabs.get(expected.id);
      if (tab.windowId !== expected.window_id ||
          (tab.url || tab.pendingUrl || '') !== expected.url ||
          (tab.title || '') !== expected.title)
        throw new Error('tab_changed');
      await chrome.tabs.remove(expected.id);
      port?.postMessage({request_id: requestId, ok: true});
      return;
    }
    throw new Error('unknown_action');
  } catch (error) {
    port?.postMessage({request_id: requestId, ok: false,
      error: String(error?.message || error).slice(0, 120)});
  }
}

function connect() {
  if (port) return;
  try {
    port = chrome.runtime.connectNative(HOST_NAME);
    port.onMessage.addListener(handleRequest);
    port.onDisconnect.addListener(() => {
      port = null;
      if (retryTimer) clearTimeout(retryTimer);
      retryTimer = setTimeout(connect, 5000);
    });
  } catch (_error) {
    retryTimer = setTimeout(connect, 5000);
  }
}

connect();
chrome.runtime.onStartup.addListener(connect);
chrome.runtime.onInstalled.addListener(connect);
