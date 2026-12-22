import { useEffect, useLayoutEffect, useRef } from "react";

export function useIntegrationTransition(open: boolean, onBack: () => void) {
    const trigger = useRef<HTMLButtonElement>(null);
    const back = useRef<HTMLButtonElement>(null);
    const heading = useRef<HTMLHeadingElement>(null);

    useLayoutEffect(() => {
        const card = trigger.current;
        const title = heading.current;
        if (!open || !card || !title || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;

        // Match the icon and label separately so the spacing can change in flight.
        const animations = Array.from(title.children, (part, index) => {
            const from = card.children[index].getBoundingClientRect();
            const to = part.getBoundingClientRect();
            const x = from.left - to.left;
            const y = from.top - to.top;
            return part.animate([
                { transform: `translate(${x}px, ${y}px) scale(${from.width / to.width})` },
                { transform: "none" },
            ], {
                duration: 450,
                easing: "cubic-bezier(.32, 0, .15, 1)",
            });
        });
        return () => animations.forEach(animation => animation.cancel());
    }, [open]);

    useEffect(() => {
        if (!open) {
            trigger.current?.focus({ preventScroll: true });
            return;
        }
        back.current?.focus({ preventScroll: true });
        function onKeyDown(event: KeyboardEvent) {
            if (event.key === "Escape") onBack();
        }
        window.addEventListener("keydown", onKeyDown);
        return () => window.removeEventListener("keydown", onKeyDown);
    }, [open, onBack]);

    return { trigger, heading, back };
}
