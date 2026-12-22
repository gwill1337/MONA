import type { ComponentProps } from "react";

const style = [
    "h-5 w-9 shrink-0 cursor-pointer appearance-none rounded-full bg-neutral-600 p-0.5 checked:bg-neutral-100",
    "focus-visible:outline focus-visible:outline-white focus-visible:outline-offset-2",
    "after:block after:size-4 after:rounded-full after:bg-white checked:after:translate-x-4 checked:after:bg-neutral-900",
    "motion-safe:transition-colors duration-300 motion-safe:after:transition-[transform,translate,background-color] after:duration-300",
].join(" ");

export function Toggle(props: ComponentProps<"input">) {
    return <input {...props} className={style} type="checkbox" role="switch" />;
}
