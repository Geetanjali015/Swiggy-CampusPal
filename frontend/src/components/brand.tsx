import { cx } from "@/lib/format";

/** The official Swiggy logo (supplied asset), shown small and unaltered. */
export function SwiggyLogo({ className = "h-5" }: { className?: string }) {
  return <img src="/images/swiggylogo.png" alt="Swiggy" className={cx("w-auto object-contain", className)} />;
}

/** Integration credit. Describes the integration only; it doesn't claim endorsement. */
export function PoweredBySwiggy({ className = "", compact = false }: { className?: string; compact?: boolean }) {
  return (
    <p className={cx("inline-flex items-center gap-2 text-xs font-medium text-muted", className)}>
      <span>{compact ? "Powered by" : "CamPal — Powered by"}</span>
      <SwiggyLogo className="h-4" />
      <span>Food integration</span>
    </p>
  );
}
