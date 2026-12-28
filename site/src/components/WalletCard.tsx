"use client";

import React, { useId, useState } from "react";
import { RoundedQr } from "@/components/RoundedQr";
import type { CryptoWallet } from "@/data/donate";

async function writeClipboard(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    const field = document.createElement("textarea");
    field.value = text;
    field.setAttribute("readonly", "");
    field.style.position = "fixed";
    field.style.left = "-9999px";
    document.body.appendChild(field);
    field.select();
    const ok = document.execCommand("copy");
    field.remove();
    return ok;
  }
}

export function WalletCard({ wallet }: { wallet: CryptoWallet }) {
  const [copied, setCopied] = useState(false);
  const [open, setOpen] = useState(true);
  const panelId = useId();
  const tokens = wallet.networks
    .flatMap((network) => network.tokens)
    .filter((token, index, all) => all.indexOf(token) === index)
    .join(", ");

  async function copyAddress() {
    const copiedOk = await writeClipboard(wallet.address);
    if (!copiedOk) return;
    setCopied(true);
    window.setTimeout(() => setCopied(false), 2000);
  }

  return (
    <article className="card p-6 sm:p-7">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="eyebrow">{wallet.label}</p>
          <h3 className="mt-2 font-display text-xl font-semibold tracking-[-0.02em] text-ink">{tokens}</h3>
        </div>
        <button
          type="button"
          className="btn-secondary"
          aria-expanded={open}
          aria-controls={panelId}
          onClick={() => setOpen((value) => !value)}
        >
          {open ? "Collapse" : "Expand"}
        </button>
      </div>

      <div id={panelId} hidden={!open} className={open ? "mt-5 flex flex-col gap-5" : undefined}>
        <div className="flex flex-col gap-5 sm:flex-row sm:items-start">
          <div className="shrink-0 self-start overflow-hidden rounded-2xl border border-line bg-white">
            <RoundedQr value={wallet.address} title={`QR code for the ${wallet.label} address`} />
          </div>
          <div className="min-w-0 flex-1">
            <p className="break-all font-mono text-[13px] leading-relaxed text-ink">{wallet.address}</p>
            <button type="button" onClick={copyAddress} className="btn-secondary mt-4">
              {copied ? "Copied" : "Copy address"}
            </button>
          </div>
        </div>

        <div>
          <p className="text-sm font-medium text-ink">Accepted on this address</p>
          <ul className="mt-3 space-y-3">
            {wallet.networks.map((network) => (
              <li key={network.name} className="text-sm leading-relaxed text-ink-muted">
                <span className="text-ink">{network.name}</span>
                <span className="text-ink-faint"> · {network.standard}</span>
                <span> · {network.tokens.join(", ")}</span>
                {network.note ? <span className="mt-0.5 block text-ink-faint">{network.note}</span> : null}
              </li>
            ))}
          </ul>
        </div>

        <p className="border-t border-line pt-4 text-xs leading-relaxed text-ink-muted">
          Only send the tokens and networks listed here. Anything else is lost.
        </p>
      </div>
    </article>
  );
}
