// The computer the app runs on, for the words the UI uses: Mac or PC, ⌘ or Ctrl, eject or safely remove.
const ua = navigator.userAgent;
export const isMac = ua.includes("Mac");
export const isWindows = ua.includes("Windows");

/** "Mac", "PC" or "computer". */
export const computer = isMac ? "Mac" : isWindows ? "PC" : "computer";

/** A shortcut with the platform's modifier: "⌘[" or "Ctrl+[". */
export const shortcut = (key: string) => (isMac ? `⌘${key}` : `Ctrl+${key}`);

/** What the user does to the drive before unplugging the Q2: "Eject", or "Safely remove" on Windows. */
export const eject = isWindows ? "Safely remove" : "Eject";
