import Gio from 'gi://Gio';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

const BUS_NAME = 'local.jarvis.WindowBridge';
const OBJECT_PATH = '/local/jarvis/WindowBridge';
const INTERFACE = `
<node>
  <interface name="local.jarvis.WindowBridge">
    <method name="ListWindows">
      <arg type="s" direction="out" name="result"/>
    </method>
    <method name="CloseWindow">
      <arg type="s" direction="in" name="identity"/>
      <arg type="s" direction="out" name="result"/>
    </method>
  </interface>
</node>`;

const PROTECTED_CLASSES = new Set([
    'terminal', 'gnome-terminal', 'gnome-terminal-server', 'xterm',
    'konsole', 'kitty', 'alacritty', 'tilix', 'xfce4-terminal',
    'terminator', 'foot', 'wezterm', 'ghostty', 'guake', 'ptyxis',
    'kgx', 'gnome-console', 'jarvis',
]);

function identity(window) {
    return {
        sequence: window.get_stable_sequence(),
        pid: window.get_pid(),
        title: window.get_title() || '',
        wm_class: window.get_wm_class() || '',
        app_id: window.get_gtk_application_id() || '',
    };
}

function protectedWindow(row) {
    const components = (row.wm_class + ' ' + row.app_id)
        .toLowerCase().split(/[.\s]+/).filter(Boolean);
    return components.some(component => PROTECTED_CLASSES.has(component)) ||
        row.app_id.toLowerCase() === 'com.jarvis.assistant';
}

function currentWindows() {
    return global.display.list_all_windows()
        .filter(window => !window.is_skip_taskbar());
}

class WindowService {
    ListWindows() {
        return JSON.stringify(currentWindows().map(identity));
    }

    CloseWindow(rawIdentity) {
        let requested;
        try {
            requested = JSON.parse(rawIdentity);
        } catch (_error) {
            return JSON.stringify({ok: false, error: 'invalid_identity'});
        }
        const matches = currentWindows().filter(window => {
            const row = identity(window);
            return row.sequence === requested.sequence &&
                row.pid === requested.pid &&
                row.title === requested.title &&
                row.wm_class === requested.wm_class &&
                row.app_id === requested.app_id;
        });
        if (matches.length !== 1 || protectedWindow(identity(matches[0])))
            return JSON.stringify({ok: false, error: 'window_changed_or_protected'});
        if (!matches[0].can_close())
            return JSON.stringify({ok: false, error: 'window_cannot_close'});
        matches[0].delete(global.get_current_time());
        return JSON.stringify({ok: true});
    }
}

export default class JarvisWindowBridge extends Extension {
    enable() {
        this._exported = null;
        this._ownerId = Gio.bus_own_name(
            Gio.BusType.SESSION,
            BUS_NAME,
            Gio.BusNameOwnerFlags.NONE,
            connection => {
                this._exported = Gio.DBusExportedObject.wrapJSObject(
                    INTERFACE, new WindowService());
                this._exported.export(connection, OBJECT_PATH);
            },
            null,
            null);
    }

    disable() {
        this._exported?.unexport();
        this._exported = null;
        if (this._ownerId)
            Gio.bus_unown_name(this._ownerId);
        this._ownerId = 0;
    }
}
