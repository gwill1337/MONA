import { control } from "./styles";
import { ChevronDown, Unplug } from "lucide-react";

export function WebhookPreview() {
    const fields = [
        ["Method", "POST"],
        ["Authentication", "None"],
        ["Retry policy", "3 attempts"],
    ];

    return (
        <fieldset disabled aria-label="Settings preview" className="integration-panel mt-5 grid min-w-0 gap-6 rounded-3xl border border-white/10 bg-linear-to-br from-white/10 to-white/5 p-5 @min-[720px]:p-8">
            <p className="text-neutral-400">Preview only. Webhook delivery is not available yet.</p>
            <label className="grid gap-2 text-neutral-400">
                Endpoint URL
                <input className={control} placeholder="https://example.com/webhook/mona" />
            </label>
            <div className="grid gap-5 @min-[500px]:grid-cols-2 @min-[720px]:grid-cols-3">
                {[...fields, ["Trigger", "Anomaly detected"], ["Cooldown", "5 minutes"]].map(([label, value]) => (
                    <label key={label} className="grid gap-2 text-neutral-400">
                        {label}
                        <button type="button" className={`${control} flex items-center justify-between`}>
                            {value}
                            <ChevronDown size={16} className="text-neutral-400" />
                        </button>
                    </label>
                ))}
                <label className="grid gap-2 text-neutral-400">
                    Headers
                    <button type="button" className={control}>+ Add header</button>
                </label>
            </div>
            <label className="grid gap-2 text-neutral-400">
                Payload template
                <textarea
                    rows={6}
                    className={`${control} resize-none leading-[1.7]`}
                    value={'{\n  "event": "anomaly",\n  "device": "{{device}}",\n  "reason": "{{reason}}"\n}'}
                    readOnly
                />
            </label>
            <footer className="flex flex-wrap items-center justify-end gap-3">
                <button type="button" className={`${control} flex items-center gap-2`}>
                    <Unplug size={16} /> Send test
                </button>
                <button type="button" className="rounded-xl bg-white px-5 py-2.5 font-medium text-black">Save changes</button>
            </footer>
        </fieldset>
    );
}
