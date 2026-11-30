"use client";

import { useRef, useState } from "react";

import { buttonClass } from "@/components/ui/button";
import { FormError, TextareaField, controlClass } from "@/components/ui/field";
import { Modal } from "@/components/ui/modal";
import { ApiRequestError } from "@/lib/api";
import { formatMoney, formatQuantity, toNumber } from "@/lib/catalog";
import { type ReturnResult, type Sale, createReturn, normalizeNumber, retryKeys } from "@/lib/sales";
import { cn } from "@/lib/utils";

/** «مرتجع»: choose quantities per line; money comes off the debt first, the rest is cash. */
export function ReturnDialog({
  sale,
  open,
  onClose,
  onDone,
}: {
  sale: Sale;
  open: boolean;
  onClose: () => void;
  onDone: (result: ReturnResult) => void;
}) {
  const [quantities, setQuantities] = useState<Record<string, string>>({});
  const [reason, setReason] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const keys = useRef(retryKeys("ret"));

  const left = (line: Sale["lines"][number]) => toNumber(line.quantity) - toNumber(line.returned_quantity);
  const chosen = sale.lines
    .map((line) => ({ line, quantity: toNumber(quantities[line.id]) }))
    .filter((entry) => entry.quantity > 0);
  const tooMany = chosen.find((entry) => entry.quantity > left(entry.line));

  // Same rule as the server: the discount is spread over the lines by value,
  // and earlier returns already took credit before cash. Piastres may differ
  // by rounding; the saved return shows the exact figures.
  const share = toNumber(sale.subtotal) > 0 ? toNumber(sale.total) / toNumber(sale.subtotal) : 0;
  const leftOnInvoice = Math.max(toNumber(sale.total) - toNumber(sale.returned_total), 0);
  const refund = Math.min(
    chosen.reduce(
      (sum, entry) =>
        sum + (toNumber(entry.line.line_total) * share * entry.quantity) / toNumber(entry.line.quantity),
      0,
    ),
    leftOnInvoice,
  );
  const creditLeft = Math.max(toNumber(sale.credit) - toNumber(sale.returned_total), 0);
  const offDebt = Math.min(refund, creditLeft);
  const cashBack = refund - offDebt;

  const onSubmit = async () => {
    if (chosen.length === 0) {
      setError("اكتب كمية المرتجع لصنف واحد على الأقل.");
      return;
    }
    if (tooMany) {
      setError(`لا يمكن إرجاع أكثر من ${formatQuantity(String(left(tooMany.line)))} من «${tooMany.line.name_ar}».`);
      return;
    }
    if (reason.trim().length < 3) {
      setError("اكتب سبب المرتجع (3 أحرف على الأقل).");
      return;
    }
    setSaving(true);
    setError(null);
    try {
      const body = {
        reason: reason.trim(),
        lines: chosen.map((entry) => ({ line_id: entry.line.id, quantity: String(entry.quantity) })),
      };
      // A retry of the same lines and reason reuses the key: recorded once.
      const result = await createReturn(sale.id, { ...body, idempotency_key: keys.current.keyFor(JSON.stringify(body)) });
      keys.current.reset();
      setQuantities({});
      setReason("");
      onDone(result);
    } catch (caught) {
      setError(caught instanceof ApiRequestError ? caught.message : "تعذّر تسجيل المرتجع.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={`مرتجع من فاتورة رقم ${sale.number}`}
      description="اكتب الكمية التي رجعت من كل صنف. ترجع للمخزون، وقيمتها تُخصم أولًا مما على العميل من هذه الفاتورة، والباقي يُرد له نقدًا."
    >
      <form
        className="space-y-4 px-5 py-4"
        onSubmit={(event) => {
          event.preventDefault();
          void onSubmit();
        }}
      >
        <ul className="divide-y divide-line rounded-md border border-line">
          {sale.lines.map((line) => {
            const available = left(line);
            const over = toNumber(quantities[line.id]) > available;
            return (
              <li key={line.id} className="flex items-center gap-3 px-3 py-2.5">
                <div className="min-w-0 flex-1 text-sm">
                  <p className="truncate font-medium text-ink">{line.name_ar}</p>
                  <p className="text-xs text-ink-muted">
                    بيع {formatQuantity(line.quantity)} {line.unit_name_ar} بسعر {formatMoney(line.unit_price)}
                    {toNumber(line.returned_quantity) > 0 ? `، رجع منه ${formatQuantity(line.returned_quantity)}` : ""}
                  </p>
                </div>
                {available > 0 ? (
                  <div className="flex w-28 shrink-0 flex-col items-stretch gap-1">
                    <input
                      inputMode="decimal"
                      aria-label={`كمية المرتجع من ${line.name_ar} (حتى ${formatQuantity(String(available))})`}
                      placeholder={`حتى ${formatQuantity(String(available))}`}
                      value={quantities[line.id] ?? ""}
                      onChange={(event) =>
                        setQuantities((current) => ({ ...current, [line.id]: normalizeNumber(event.target.value) }))
                      }
                      aria-invalid={over || undefined}
                      aria-describedby={over ? `over-${line.id}` : undefined}
                      className={cn(controlClass, "tabular-nums", over && "border-red-300 focus:border-red-400 focus:ring-red-100")}
                    />
                    {over ? (
                      <p id={`over-${line.id}`} className="text-xs text-red-700">
                        المتبقي {formatQuantity(String(available))} فقط
                      </p>
                    ) : null}
                  </div>
                ) : (
                  <span className="text-xs text-ink-muted">رجع بالكامل</span>
                )}
              </li>
            );
          })}
        </ul>
        <TextareaField
          label="سبب المرتجع *"
          name="return-reason"
          value={reason}
          onChange={(event) => setReason(event.target.value)}
          maxLength={300}
          rows={2}
          placeholder="الزبون رجّع شيكارة مفتوحة"
        />
        {refund > 0 && !tooMany ? (
          <dl className="space-y-1 rounded-md border border-line px-3 py-2.5 text-sm" aria-live="polite">
            <div className="flex justify-between gap-3">
              <dt className="font-medium text-ink">{offDebt > 0 ? "قيمة المرتجع" : "قيمة المرتجع، تُرد نقدًا"}</dt>
              <dd className="tabular-nums font-semibold text-ink">{formatMoney(String(refund))}</dd>
            </div>
            {offDebt > 0 ? (
              <div className="flex justify-between gap-3 text-ink-muted">
                <dt>تُخصم مما على العميل</dt>
                <dd className="tabular-nums">{formatMoney(String(offDebt))}</dd>
              </div>
            ) : null}
            {offDebt > 0 && cashBack > 0 ? (
              <div className="flex justify-between gap-3 text-ink-muted">
                <dt>تُرد نقدًا</dt>
                <dd className="tabular-nums">{formatMoney(String(cashBack))}</dd>
              </div>
            ) : null}
          </dl>
        ) : null}
        <FormError>{error}</FormError>
        <div className="flex flex-wrap justify-end gap-2">
          <button type="button" onClick={onClose} className={buttonClass("ghost")}>
            إلغاء
          </button>
          <button type="submit" disabled={saving} className={buttonClass("primary")}>
            {saving ? "جارٍ التسجيل…" : "تسجيل المرتجع"}
          </button>
        </div>
      </form>
    </Modal>
  );
}
