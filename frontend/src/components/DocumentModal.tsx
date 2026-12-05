"use client";

import React, { useEffect, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  FileText,
  Loader2,
  Save,
  X,
  XCircle,
} from "lucide-react";
import {
  correctDocument,
  DocumentChunk,
  DocumentResultResponse,
  DocumentStatus,
  getDocumentChunks,
  getDocumentResult,
  InvoiceData,
} from "@/lib/api";

interface DocumentModalProps {
  documentId: string | null;
  onClose: () => void;
  onUpdated: () => void;
}

const CHECK_LABELS: Record<string, string> = {
  line_items_sum_check: "Line Items Math Check",
  tax_addition_check: "Tax Addition Check",
  completeness_check: "Mandatory Fields Check",
  duplicate_check: "Duplicate Invoice Check",
};

function getStatusBadgeClasses(status: DocumentStatus): string {
  switch (status) {
    case "COMPLETED":
      return "bg-emerald-50 text-emerald-700 border-emerald-200";
    case "REQUIRES_REVIEW":
      return "bg-amber-50 text-amber-700 border-amber-200";
    case "FAILED":
      return "bg-rose-50 text-rose-700 border-rose-200";
    case "PROCESSING":
    case "PENDING":
    default:
      return "bg-sky-50 text-sky-700 border-sky-200";
  }
}

export default function DocumentModal({
  documentId,
  onClose,
  onUpdated,
}: DocumentModalProps) {
  const [loading, setLoading] = useState(Boolean(documentId));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saveMessage, setSaveMessage] = useState<string | null>(null);
  const [result, setResult] = useState<DocumentResultResponse | null>(null);

  const [formState, setFormState] = useState({
    supplier_name: "",
    customer_name: "",
    invoice_number: "",
    invoice_date: "",
    subtotal: "",
    tax: "",
    total: "",
    currency: "USD",
  });

  const [showChunks, setShowChunks] = useState(false);
  const [chunksLoading, setChunksLoading] = useState(false);
  const [chunks, setChunks] = useState<DocumentChunk[] | null>(null);

  useEffect(() => {
    if (!documentId) return;

    let cancelled = false;
    getDocumentResult(documentId)
      .then((data) => {
        if (cancelled) return;
        setResult(data);
        const inv = data.extraction?.invoice_data;
        if (inv) {
          setFormState({
            supplier_name: inv.supplier_name ?? "",
            customer_name: inv.customer_name ?? "",
            invoice_number: inv.invoice_number ?? "",
            invoice_date: inv.invoice_date ?? "",
            subtotal: inv.subtotal !== null && inv.subtotal !== undefined ? String(inv.subtotal) : "",
            tax: inv.tax !== null && inv.tax !== undefined ? String(inv.tax) : "",
            total: inv.total !== null && inv.total !== undefined ? String(inv.total) : "",
            currency: inv.currency ?? "USD",
          });
        }
      })
      .catch((err) => {
        if (cancelled) return;
        setError(
          err?.response?.data?.detail ||
            err?.message ||
            "Failed to load document details."
        );
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [documentId]);

  if (!documentId) return null;

  const handleToggleChunks = async () => {
    const nextState = !showChunks;
    setShowChunks(nextState);
    if (nextState && chunks === null) {
      setChunksLoading(true);
      try {
        const res = await getDocumentChunks(documentId);
        setChunks(res.chunks);
      } catch {
        setChunks([]);
      } finally {
        setChunksLoading(false);
      }
    }
  };

  const handleSaveCorrections = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!result?.extraction) return;

    setSaving(true);
    setError(null);
    setSaveMessage(null);

    const parsedTotal = Number(formState.total);
    if (Number.isNaN(parsedTotal)) {
      setError("Total must be a valid number.");
      setSaving(false);
      return;
    }

    const payload: Partial<InvoiceData> = {
      supplier_name: formState.supplier_name.trim() || null,
      customer_name: formState.customer_name.trim() || null,
      invoice_number: formState.invoice_number.trim() || null,
      invoice_date: formState.invoice_date.trim() || null,
      subtotal: formState.subtotal.trim() === "" ? null : Number(formState.subtotal),
      tax: formState.tax.trim() === "" ? null : Number(formState.tax),
      total: parsedTotal,
      currency: formState.currency.trim() || "USD",
    };

    try {
      const updated = await correctDocument(documentId, payload);
      setResult((prev) =>
        prev
          ? {
              ...prev,
              document: {
                ...prev.document,
                status: updated.status,
              },
              extraction: {
                ...prev.extraction!,
                invoice_data: updated.extraction.invoice_data,
                is_manually_corrected: updated.extraction.is_manually_corrected,
              },
              validation: updated.validation,
            }
          : prev
      );
      setSaveMessage(
        updated.status === "COMPLETED"
          ? "Corrections saved and all validation checks passed."
          : "Corrections saved, but document still requires review."
      );
      onUpdated();
    } catch (err: unknown) {
      const axiosErr = err as { response?: { data?: { detail?: unknown } }; message?: string };
      const detail = axiosErr?.response?.data?.detail;
      setError(
        typeof detail === "string"
          ? detail
          : axiosErr?.message || "Failed to save corrections."
      );
    } finally {
      setSaving(false);
    }
  };

  const extraction = result?.extraction?.invoice_data;
  const validation = result?.validation;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/60 p-4 backdrop-blur-xs">
      <div className="flex max-h-[90vh] w-full max-w-4xl flex-col overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-2xl">
        {/* Modal Header */}
        <div className="flex items-center justify-between border-b border-slate-200 bg-slate-50 px-6 py-4">
          <div className="flex items-center gap-3 min-w-0">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-indigo-100 text-indigo-600">
              <FileText className="h-5 w-5" />
            </div>
            <div className="min-w-0">
              <h2 className="truncate text-lg font-semibold text-slate-900">
                {result?.document.filename || "Document Inspection"}
              </h2>
              <p className="truncate text-xs text-slate-500 font-mono">
                ID: {documentId}
                {result?.document.file_type ? ` • ${result.document.file_type}` : ""}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-3">
            {result?.document.status && (
              <span
                className={`rounded-full border px-3 py-1 text-xs font-semibold ${getStatusBadgeClasses(
                  result.document.status
                )}`}
              >
                {result.document.status}
              </span>
            )}
            <button
              onClick={onClose}
              className="rounded-lg p-1.5 text-slate-400 transition hover:bg-slate-200 hover:text-slate-700"
              aria-label="Close modal"
            >
              <X className="h-5 w-5" />
            </button>
          </div>
        </div>

        {/* Modal Body */}
        <div className="flex-1 overflow-y-auto p-6 space-y-6">
          {loading ? (
            <div className="flex flex-col items-center justify-center py-16 text-slate-500">
              <Loader2 className="h-8 w-8 animate-spin text-indigo-600 mb-3" />
              <p className="text-sm">Loading document extraction & validation...</p>
            </div>
          ) : (
            <>
              {error && (
                <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">
                  {error}
                </div>
              )}

              {saveMessage && (
                <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-700">
                  {saveMessage}
                </div>
              )}

              {result?.document.error_message && (
                <div className="rounded-xl border border-rose-200 bg-rose-50 p-4">
                  <h3 className="text-sm font-semibold text-rose-800">
                    Processing Error
                  </h3>
                  <p className="mt-1 text-sm text-rose-700">
                    {result.document.error_message}
                  </p>
                </div>
              )}

              {/* Validation Status Panel */}
              {validation && (
                <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-4 space-y-3">
                  <div className="flex items-center justify-between">
                    <h3 className="text-sm font-semibold text-slate-900">
                      Validation Status Panel
                    </h3>
                    <span
                      className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium ${
                        validation.is_valid
                          ? "bg-emerald-100 text-emerald-800"
                          : "bg-amber-100 text-amber-800"
                      }`}
                    >
                      {validation.is_valid ? (
                        <>
                          <CheckCircle2 className="h-3.5 w-3.5" />
                          All Checks Passed
                        </>
                      ) : (
                        <>
                          <AlertTriangle className="h-3.5 w-3.5" />
                          Requires Review
                        </>
                      )}
                    </span>
                  </div>

                  <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                    {Object.entries(validation.checks_performed || {}).map(
                      ([key, value]) => {
                        const passed = value === true;
                        const skipped = value === "skipped";
                        return (
                          <div
                            key={key}
                            className="flex items-center justify-between rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs"
                          >
                            <span className="font-medium text-slate-700">
                              {CHECK_LABELS[key] || key}
                            </span>
                            {passed ? (
                              <span className="inline-flex items-center gap-1 font-semibold text-emerald-600">
                                <CheckCircle2 className="h-3.5 w-3.5" />
                                Passed
                              </span>
                            ) : skipped ? (
                              <span className="inline-flex items-center gap-1 font-medium text-slate-400">
                                Skipped
                              </span>
                            ) : (
                              <span className="inline-flex items-center gap-1 font-semibold text-rose-600">
                                <XCircle className="h-3.5 w-3.5" />
                                Failed
                              </span>
                            )}
                          </div>
                        );
                      }
                    )}
                  </div>

                  {validation.errors.length > 0 && (
                    <div className="rounded-lg border border-rose-200 bg-rose-50 p-3">
                      <p className="text-xs font-semibold uppercase tracking-wide text-rose-800">
                        Validation Errors
                      </p>
                      <ul className="mt-1.5 list-disc space-y-1 pl-4 text-xs text-rose-700">
                        {validation.errors.map((errMsg, idx) => (
                          <li key={idx}>{errMsg}</li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {validation.warnings.length > 0 && (
                    <div className="rounded-lg border border-amber-200 bg-amber-50 p-3">
                      <p className="text-xs font-semibold uppercase tracking-wide text-amber-800">
                        Warnings
                      </p>
                      <ul className="mt-1.5 list-disc space-y-1 pl-4 text-xs text-amber-700">
                        {validation.warnings.map((warnMsg, idx) => (
                          <li key={idx}>{warnMsg}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                </div>
              )}

              {/* Extraction Fields (Editable Form) */}
              {extraction ? (
                <form onSubmit={handleSaveCorrections} className="space-y-4">
                  <div className="flex items-center justify-between">
                    <h3 className="text-sm font-semibold text-slate-900">
                      Extracted Invoice Fields
                    </h3>
                    {result?.extraction?.is_manually_corrected && (
                      <span className="rounded-md bg-indigo-50 px-2 py-0.5 text-xs font-medium text-indigo-700">
                        Manually Corrected
                      </span>
                    )}
                  </div>

                  <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
                    <div>
                      <label className="block text-xs font-medium text-slate-600 mb-1">
                        Supplier Name
                      </label>
                      <input
                        type="text"
                        value={formState.supplier_name}
                        onChange={(e) =>
                          setFormState((s) => ({ ...s, supplier_name: e.target.value }))
                        }
                        className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none focus:ring-1 focus:ring-indigo-500"
                        placeholder="Null"
                      />
                    </div>

                    <div>
                      <label className="block text-xs font-medium text-slate-600 mb-1">
                        Customer Name
                      </label>
                      <input
                        type="text"
                        value={formState.customer_name}
                        onChange={(e) =>
                          setFormState((s) => ({ ...s, customer_name: e.target.value }))
                        }
                        className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none focus:ring-1 focus:ring-indigo-500"
                        placeholder="Null"
                      />
                    </div>

                    <div>
                      <label className="block text-xs font-medium text-slate-600 mb-1">
                        Invoice #
                      </label>
                      <input
                        type="text"
                        value={formState.invoice_number}
                        onChange={(e) =>
                          setFormState((s) => ({ ...s, invoice_number: e.target.value }))
                        }
                        className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none focus:ring-1 focus:ring-indigo-500"
                        placeholder="Null"
                      />
                    </div>

                    <div>
                      <label className="block text-xs font-medium text-slate-600 mb-1">
                        Invoice Date (YYYY-MM-DD)
                      </label>
                      <input
                        type="text"
                        value={formState.invoice_date}
                        onChange={(e) =>
                          setFormState((s) => ({ ...s, invoice_date: e.target.value }))
                        }
                        className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none focus:ring-1 focus:ring-indigo-500"
                        placeholder="YYYY-MM-DD"
                      />
                    </div>

                    <div>
                      <label className="block text-xs font-medium text-slate-600 mb-1">
                        Subtotal
                      </label>
                      <input
                        type="number"
                        step="0.01"
                        value={formState.subtotal}
                        onChange={(e) =>
                          setFormState((s) => ({ ...s, subtotal: e.target.value }))
                        }
                        className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none focus:ring-1 focus:ring-indigo-500"
                        placeholder="Null"
                      />
                    </div>

                    <div>
                      <label className="block text-xs font-medium text-slate-600 mb-1">
                        Tax
                      </label>
                      <input
                        type="number"
                        step="0.01"
                        value={formState.tax}
                        onChange={(e) =>
                          setFormState((s) => ({ ...s, tax: e.target.value }))
                        }
                        className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none focus:ring-1 focus:ring-indigo-500"
                        placeholder="Null"
                      />
                    </div>

                    <div>
                      <label className="block text-xs font-medium text-slate-600 mb-1">
                        Total
                      </label>
                      <input
                        type="number"
                        step="0.01"
                        required
                        value={formState.total}
                        onChange={(e) =>
                          setFormState((s) => ({ ...s, total: e.target.value }))
                        }
                        className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm font-semibold text-slate-900 focus:border-indigo-500 focus:outline-none focus:ring-1 focus:ring-indigo-500"
                      />
                    </div>

                    <div>
                      <label className="block text-xs font-medium text-slate-600 mb-1">
                        Currency
                      </label>
                      <input
                        type="text"
                        value={formState.currency}
                        onChange={(e) =>
                          setFormState((s) => ({ ...s, currency: e.target.value }))
                        }
                        className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none focus:ring-1 focus:ring-indigo-500"
                      />
                    </div>
                  </div>

                  <div className="flex justify-end">
                    <button
                      type="submit"
                      disabled={saving}
                      className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-4 py-2 text-sm font-semibold text-white shadow-xs transition hover:bg-indigo-700 disabled:opacity-50"
                    >
                      {saving ? (
                        <Loader2 className="h-4 w-4 animate-spin" />
                      ) : (
                        <Save className="h-4 w-4" />
                      )}
                      Save Corrections
                    </button>
                  </div>
                </form>
              ) : (
                <div className="rounded-xl border border-slate-200 bg-slate-50 p-4 text-sm text-slate-600">
                  No structured extraction data available yet for this document.
                </div>
              )}

              {/* Line Items Table */}
              {extraction && (
                <div className="space-y-2">
                  <h3 className="text-sm font-semibold text-slate-900">
                    Line Items ({extraction.line_items.length})
                  </h3>
                  <div className="overflow-x-auto rounded-xl border border-slate-200">
                    <table className="min-w-full divide-y divide-slate-200 text-sm">
                      <thead className="bg-slate-50 text-left text-xs font-semibold uppercase tracking-wide text-slate-500">
                        <tr>
                          <th className="px-4 py-2.5">Description</th>
                          <th className="px-4 py-2.5 text-right">Qty</th>
                          <th className="px-4 py-2.5 text-right">Unit Price</th>
                          <th className="px-4 py-2.5 text-right">Amount</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100 bg-white">
                        {extraction.line_items.length === 0 ? (
                          <tr>
                            <td
                              colSpan={4}
                              className="px-4 py-4 text-center text-xs text-slate-400"
                            >
                              No line items extracted.
                            </td>
                          </tr>
                        ) : (
                          extraction.line_items.map((item, idx) => (
                            <tr key={idx} className="hover:bg-slate-50">
                              <td className="px-4 py-2.5 text-slate-800">
                                {item.description}
                              </td>
                              <td className="px-4 py-2.5 text-right text-slate-600">
                                {item.quantity ?? "—"}
                              </td>
                              <td className="px-4 py-2.5 text-right text-slate-600">
                                {item.unit_price !== null
                                  ? item.unit_price.toFixed(2)
                                  : "—"}
                              </td>
                              <td className="px-4 py-2.5 text-right font-medium text-slate-900">
                                {item.amount.toFixed(2)}
                              </td>
                            </tr>
                          ))
                        )}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}

              {/* Extracted Raw Chunks Preview Toggle */}
              <div className="rounded-xl border border-slate-200">
                <button
                  type="button"
                  onClick={handleToggleChunks}
                  className="flex w-full items-center justify-between px-4 py-3 text-left text-sm font-semibold text-slate-800 hover:bg-slate-50"
                >
                  <span>Extracted Raw Chunks Preview</span>
                  {showChunks ? (
                    <ChevronUp className="h-4 w-4 text-slate-500" />
                  ) : (
                    <ChevronDown className="h-4 w-4 text-slate-500" />
                  )}
                </button>

                {showChunks && (
                  <div className="border-t border-slate-200 bg-slate-50 p-4 space-y-3">
                    {chunksLoading ? (
                      <div className="flex items-center gap-2 text-xs text-slate-500">
                        <Loader2 className="h-4 w-4 animate-spin" />
                        Loading raw chunks...
                      </div>
                    ) : !chunks || chunks.length === 0 ? (
                      <p className="text-xs text-slate-500">
                        No extracted text chunks available.
                      </p>
                    ) : (
                      chunks.map((chunk) => (
                        <div
                          key={chunk.id}
                          className="rounded-lg border border-slate-200 bg-white p-3"
                        >
                          <p className="mb-1 text-xs font-semibold text-indigo-600">
                            Chunk #{chunk.chunk_index}
                          </p>
                          <pre className="whitespace-pre-wrap break-words font-mono text-xs text-slate-700">
                            {chunk.text}
                          </pre>
                        </div>
                      ))
                    )}
                  </div>
                )}
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
