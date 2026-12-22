import type { PointerEvent } from "react";

export function trackGlare({ currentTarget, clientX, clientY, pointerType }: PointerEvent<HTMLButtonElement>) {
    if (pointerType === "touch") return;
    const { left, top, width, height } = currentTarget.getBoundingClientRect();
    currentTarget.style.setProperty("--glare-x", `${100 * (clientX - left) / width}%`);
    currentTarget.style.setProperty("--glare-y", `${100 * (clientY - top) / height}%`);
}
