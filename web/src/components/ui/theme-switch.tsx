"use client";

import { Monitor, Moon, Sun, type LucideIcon } from "lucide-react";
import { useEffect, useId, useSyncExternalStore } from "react";
import { currentTheme, paintBrowserBar, setTheme, subscribeTheme, type ThemeChoice } from "@/lib/theme";

const OPTIONS: { value: ThemeChoice; label: string; icon: LucideIcon }[] = [
  { value: "system", label: "System", icon: Monitor },
  { value: "light", label: "Light", icon: Sun },
  { value: "dark", label: "Dark", icon: Moon },
];

/** System / Light / Dark as three radios in a pill (D53). The server can't see the saved choice, so it renders
 *  "system" and React corrects `checked` as soon as it starts. The thumb and the dark icon come from CSS reading
 *  <html data-theme>, which the head script set before the first paint, so nothing on screen moves. */
export function ThemeSwitch() {
  const theme = useSyncExternalStore(subscribeTheme, currentTheme, (): ThemeChoice => "system");
  const name = useId(); // radios group by name; a unique one keeps two switches apart

  useEffect(() => {
    paintBrowserBar(theme);
  }, [theme]);

  return (
    <div role="radiogroup" aria-label="Theme" className="theme-switch">
      <span className="theme-thumb" aria-hidden="true" />
      {OPTIONS.map(({ value, label, icon: Icon }) => (
        <label key={value} className="theme-option" data-value={value} title={label}>
          <input
            type="radio"
            className="sr-only"
            name={name}
            value={value}
            checked={theme === value}
            onChange={() => setTheme(value)}
          />
          <Icon className="icon size-4" aria-hidden="true" />
          <span className="sr-only">{label}</span>
        </label>
      ))}
    </div>
  );
}
