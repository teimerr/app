import type { KeyboardEvent } from 'react';

/** React Native Web's Pressable only handles Space on buttons. */
export function checkboxKeyboardProps(onToggle: () => void) {
  return {
    onKeyDown(event: KeyboardEvent) {
      if (event.key !== ' ') return;
      event.preventDefault();
      if (!event.repeat) onToggle();
    },
  };
}
