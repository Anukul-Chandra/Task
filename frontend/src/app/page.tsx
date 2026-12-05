"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  Activity,
  AlertCircle,
  CheckCircle2,
  Eye,
  FileSpreadsheet,
  FileText,
  Filter,
  Image as ImageIcon,
  Loader2,
  RefreshCw,
  RotateCcw,
  Search,
  Sparkles,
  UploadCloud,
} from "lucide-react";
import DocumentModal from "@/components/DocumentModal";
import {
  checkHealth,
  DocumentStatus,
  filterDocuments,
  FilteredDocumentItem,
  getDocumentStatus,
  retryDocument,
  semanticSearch,
  SemanticDocumentResult,
  uploadDocument,
} from "@/lib/api";

type SearchTab = "semantic" | "filter";

function StatusBadge({ status }: { status: DocumentStatus }) {
  switch (status) {
    case "COMPLETED":
      return (
        <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-0.5 text-xs font-semibold text-emerald-700">
          <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />
          COMPLETED
        </span>
      );
    case "REQUIRES_REVIEW":
      return (
        <span className="inline-flex items-center gap-1.5 rounded-full border border-amber-200 bg-amber-50 px-2.5 py-0.5 text-xs font-semibold text-amber-700">
          <span className="h-1.5 w-1.5 rounded-full bg-amber-500" />
          REQUIRES_REVIEW
        </span>
      );
    case "FAILED":
      return (
        <span className="inline-flex items-center gap-1.5 rounded-full border border-rose-200 bg-rose-50 px-2.5 py-0.5 text-xs font-semibold text-rose-700">
          <span className="h-1.5 w-1.5 rounded-full bg-rose-500" />
          FAILED
        </span>
      );
    case "PROCESSING":
    case "PENDING":
    default:
      return (
        <span className="inline-flex items-center gap-1.5 rounded-full border border-sky-200 bg-sky-50 px-2.5 py-0.5 text-xs font-semibold text-sky-700">
          <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-sky-500" />
          {status}
        </span>
      );
  }
}

function FileTypeIcon({ fileType }: { fileType: string }) {
  if (fileType === "SPREADSHEET") {
    return <FileSpreadsheet className="h-4 w-4 text-emerald-600" />;
  }
  if (fileType === "IMAGE") {
    return <ImageIcon className="h-4 w-4 text-purple-600" />;
  }
  return <FileText className="h-4 w-4 text-indigo-600" />;
}

export default function DashboardPage() {
  const [backendHealthy, setBackendHealthy] = useState<boolean | null>(null);
  const [documents, setDocuments] = useState<FilteredDocumentItem[]>([]);
  const [totalDocs, setTotalDocs] = useState(0);
  const [loadingDocs, setLoadingDocs] = useState(true);

  const [isDragging, setIsDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [uploadNotice, setUploadNotice] = useState<{
    type: "success" | "error";
    text: string;
  } | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const [activeTab, setActiveTab] = useState<SearchTab>("semantic");

  // Semantic search state
  const [semanticQuery, setSemanticQuery] = useState("");
  const [semanticLoading, setSemanticLoading] = useState(false);
  const [semanticError, setSemanticError] = useState<string | null>(null);
  const [semanticResults, setSemanticResults] = useState<
    SemanticDocumentResult[] | null
  >(null);

  // Attribute filter state
  const [filterStatus, setFilterStatus] = useState("");
  const [filterSupplier, setFilterSupplier] = useState("");
  const [filterInvoiceNum, setFilterInvoiceNum] = useState("");
  const [filterMinTotal, setFilterMinTotal] = useState("");
  const [filterMaxTotal, setFilterMaxTotal] = useState("");

  const [selectedDocId, setSelectedDocId] = useState<string | null>(null);
  const [retryingId, setRetryingId] = useState<string | null>(null);

  const fetchHealth = useCallback(async () => {
    try {
      const res = await checkHealth();
      setBackendHealthy(res.status === "healthy");
    } catch {
      setBackendHealthy(false);
    }
  }, []);

  const fetchDocuments = useCallback(async () => {
    setLoadingDocs(true);
    try {
      const res = await filterDocuments({
        status: filterStatus || undefined,
        supplier_name: filterSupplier || undefined,
        invoice_number: filterInvoiceNum || undefined,
        min_total: filterMinTotal ? Number(filterMinTotal) : undefined,
        max_total: filterMaxTotal ? Number(filterMaxTotal) : undefined,
        limit: 50,
      });
      setDocuments(res.results);
      setTotalDocs(res.total);
    } catch {
      // Keep existing state if backend temporarily unreachable
    } finally {
      setLoadingDocs(false);
    }
  }, [
    filterStatus,
    filterSupplier,
    filterInvoiceNum,
    filterMinTotal,
    filterMaxTotal,
  ]);

  useEffect(() => {
    let active = true;
    const init = async () => {
      try {
        const res = await checkHealth();
        if (active) setBackendHealthy(res.status === "healthy");
      } catch {
        if (active) setBackendHealthy(false);
      }
      try {
        const docs = await filterDocuments({ limit: 50 });
        if (active) {
          setDocuments(docs.results);
          setTotalDocs(docs.total);
        }
      } catch {
        // Keep existing state if backend temporarily unreachable
      } finally {
        if (active) setLoadingDocs(false);
      }
    };
    void init();
    const healthTimer = setInterval(fetchHealth, 15000);
    return () => {
      active = false;
      clearInterval(healthTimer);
    };
  }, [fetchHealth]);

  // Periodic polling for PENDING / PROCESSING documents
  useEffect(() => {
    const activePending = documents.filter(
      (d) => d.status === "PENDING" || d.status === "PROCESSING"
    );
    if (activePending.length === 0) return;

    const timer = setInterval(async () => {
      try {
        const updates = await Promise.all(
          activePending.map((d) => getDocumentStatus(d.document_id))
        );
        const statusMap = new Map(updates.map((u) => [u.id, u.status]));
        let anyFinished = false;

        setDocuments((prev) =>
          prev.map((doc) => {
            const nextStatus = statusMap.get(doc.document_id);
            if (!nextStatus) return doc;
            if (nextStatus !== "PENDING" && nextStatus !== "PROCESSING") {
              anyFinished = true;
            }
            return { ...doc, status: nextStatus };
          })
        );

        if (anyFinished) {
          fetchDocuments();
        }
      } catch {
        // Ignore transient polling errors
      }
    }, 3000);

    return () => clearInterval(timer);
  }, [documents, fetchDocuments]);

  const handleFilesUpload = async (files: FileList | File[]) => {
    const fileArray = Array.from(files);
    if (fileArray.length === 0) return;

    setUploading(true);
    setUploadNotice(null);

    let successCount = 0;
    const errors: string[] = [];

    for (const file of fileArray) {
      try {
        await uploadDocument(file);
        successCount += 1;
      } catch (err: unknown) {
        const axiosErr = err as {
          response?: { data?: { detail?: unknown } };
          message?: string;
        };
        const detail = axiosErr?.response?.data?.detail;
        const msg =
          typeof detail === "string"
            ? detail
            : typeof detail === "object" && detail !== null && "error" in detail
            ? String((detail as { error: unknown }).error)
            : axiosErr?.message || "Upload failed";
        errors.push(`${file.name}: ${msg}`);
      }
    }

    if (errors.length > 0) {
      setUploadNotice({
        type: "error",
        text: `Uploaded ${successCount}/${fileArray.length} file(s). Errors: ${errors.join(" | ")}`,
      });
    } else {
      setUploadNotice({
        type: "success",
        text: `Successfully queued ${successCount} document(s) for extraction & validation.`,
      });
    }

    setUploading(false);
    await fetchDocuments();
  };

  const handleSemanticSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!semanticQuery.trim()) {
      setSemanticResults(null);
      return;
    }

    setSemanticLoading(true);
    setSemanticError(null);
    try {
      const res = await semanticSearch(semanticQuery.trim(), 5, 0.2);
      setSemanticResults(res.results);
    } catch (err: unknown) {
      const axiosErr = err as {
        response?: { data?: { detail?: string } };
        message?: string;
      };
      setSemanticError(
        axiosErr?.response?.data?.detail ||
          axiosErr?.message ||
          "Semantic search failed."
      );
    } finally {
      setSemanticLoading(false);
    }
  };

  const handleFilterSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    fetchDocuments();
  };

  const handleResetFilters = () => {
    setFilterStatus("");
    setFilterSupplier("");
    setFilterInvoiceNum("");
    setFilterMinTotal("");
    setFilterMaxTotal("");
  };

  const handleRetry = async (docId: string) => {
    setRetryingId(docId);
    try {
      await retryDocument(docId);
      setDocuments((prev) =>
        prev.map((d) =>
          d.document_id === docId ? { ...d, status: "PENDING" } : d
        )
      );
    } catch {
      // Refresh list on error
      await fetchDocuments();
    } finally {
      setRetryingId(null);
    }
  };

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      {/* Header */}
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-7xl items-center justify-between px-4 py-4 sm:px-6 lg:px-8">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-600 text-white shadow-xs">
              <FileText className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-xl font-bold tracking-tight text-slate-900">
                AI Document Intelligence Engine
              </h1>
              <p className="text-xs text-slate-500">
                Multi-format ingestion, LLM extraction, deterministic validation & semantic search
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2 rounded-full border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-medium">
            <Activity
              className={`h-3.5 w-3.5 ${
                backendHealthy === true
                  ? "text-emerald-600"
                  : backendHealthy === false
                  ? "text-rose-600"
                  : "text-slate-400"
              }`}
            />
            {backendHealthy === true ? (
              <span className="text-emerald-700">API Connected</span>
            ) : backendHealthy === false ? (
              <span className="text-rose-700">API Offline</span>
            ) : (
              <span className="text-slate-500">Checking API...</span>
            )}
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-7xl space-y-6 px-4 py-6 sm:px-6 lg:px-8">
        {/* Upload Zone */}
        <section
          onDragOver={(e) => {
            e.preventDefault();
            setIsDragging(true);
          }}
          onDragLeave={() => setIsDragging(false)}
          onDrop={(e) => {
            e.preventDefault();
            setIsDragging(false);
            if (e.dataTransfer.files?.length) {
              handleFilesUpload(e.dataTransfer.files);
            }
          }}
          onClick={() => fileInputRef.current?.click()}
          className={`cursor-pointer rounded-2xl border-2 border-dashed p-8 text-center transition ${
            isDragging
              ? "border-indigo-500 bg-indigo-50/70"
              : "border-slate-300 bg-white hover:border-indigo-400 hover:bg-slate-50/60"
          }`}
        >
          <input
            ref={fileInputRef}
            type="file"
            multiple
            accept=".pdf,.png,.jpg,.jpeg,.tiff,.tif,.xlsx,.xls,.csv"
            className="hidden"
            onChange={(e) => {
              if (e.target.files?.length) {
                handleFilesUpload(e.target.files);
                e.target.value = "";
              }
            }}
          />
          <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-indigo-50 text-indigo-600">
            {uploading ? (
              <Loader2 className="h-6 w-6 animate-spin" />
            ) : (
              <UploadCloud className="h-6 w-6" />
            )}
          </div>
          <p className="mt-3 text-sm font-semibold text-slate-900">
            {uploading
              ? "Uploading & dispatching to processing queue..."
              : "Drag & drop documents here, or click to browse"}
          </p>
          <p className="mt-1 text-xs text-slate-500">
            Supports multi-file upload: PDF (digital & scanned), PNG, JPG, TIFF, XLSX, XLS, CSV
          </p>
        </section>

        {uploadNotice && (
          <div
            className={`flex items-center gap-2 rounded-xl border px-4 py-3 text-sm ${
              uploadNotice.type === "success"
                ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                : "border-rose-200 bg-rose-50 text-rose-800"
            }`}
          >
            {uploadNotice.type === "success" ? (
              <CheckCircle2 className="h-4 w-4 shrink-0" />
            ) : (
              <AlertCircle className="h-4 w-4 shrink-0" />
            )}
            <span>{uploadNotice.text}</span>
          </div>
        )}

        {/* Hybrid Search & Filter Bar */}
        <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 pb-3">
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => setActiveTab("semantic")}
                className={`inline-flex items-center gap-2 rounded-xl px-4 py-2 text-sm font-semibold transition ${
                  activeTab === "semantic"
                    ? "bg-indigo-600 text-white shadow-xs"
                    : "bg-slate-100 text-slate-600 hover:bg-slate-200"
                }`}
              >
                <Sparkles className="h-4 w-4" />
                Semantic Search
              </button>
              <button
                type="button"
                onClick={() => setActiveTab("filter")}
                className={`inline-flex items-center gap-2 rounded-xl px-4 py-2 text-sm font-semibold transition ${
                  activeTab === "filter"
                    ? "bg-indigo-600 text-white shadow-xs"
                    : "bg-slate-100 text-slate-600 hover:bg-slate-200"
                }`}
              >
                <Filter className="h-4 w-4" />
                Keyword / Attribute Filter
              </button>
            </div>

            <button
              type="button"
              onClick={fetchDocuments}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-50"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh List
            </button>
          </div>

          {activeTab === "semantic" ? (
            <div className="space-y-4">
              <form onSubmit={handleSemanticSubmit} className="flex gap-2">
                <div className="relative flex-1">
                  <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
                  <input
                    type="text"
                    value={semanticQuery}
                    onChange={(e) => setSemanticQuery(e.target.value)}
                    placeholder="Ask a natural language question (e.g. 'cloud hosting charges from AWS' or 'consulting services')..."
                    className="w-full rounded-xl border border-slate-300 py-2.5 pl-10 pr-4 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none focus:ring-1 focus:ring-indigo-500"
                  />
                </div>
                <button
                  type="submit"
                  disabled={semanticLoading}
                  className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-5 py-2.5 text-sm font-semibold text-white transition hover:bg-indigo-700 disabled:opacity-50"
                >
                  {semanticLoading ? (
                    <Loader2 className="h-4 w-4 animate-spin" />
                  ) : (
                    <Sparkles className="h-4 w-4" />
                  )}
                  Search
                </button>
                {semanticResults !== null && (
                  <button
                    type="button"
                    onClick={() => {
                      setSemanticQuery("");
                      setSemanticResults(null);
                      setSemanticError(null);
                    }}
                    className="rounded-xl border border-slate-300 px-4 py-2.5 text-sm font-medium text-slate-600 hover:bg-slate-50"
                  >
                    Clear
                  </button>
                )}
              </form>

              {semanticError && (
                <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">
                  {semanticError}
                </div>
              )}

              {semanticResults !== null && (
                <div className="space-y-3">
                  <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                    Semantic Matches ({semanticResults.length})
                  </p>
                  {semanticResults.length === 0 ? (
                    <p className="rounded-xl border border-slate-200 bg-slate-50 p-4 text-sm text-slate-500">
                      No matching document chunks found above similarity threshold.
                    </p>
                  ) : (
                    <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                      {semanticResults.map((item) => (
                        <div
                          key={item.document_id}
                          className="rounded-xl border border-slate-200 bg-slate-50/60 p-4 space-y-2"
                        >
                          <div className="flex items-start justify-between gap-2">
                            <div className="min-w-0">
                              <p className="truncate text-sm font-semibold text-slate-900">
                                {item.filename}
                              </p>
                              <p className="text-xs text-slate-500">
                                {item.invoice_data?.supplier_name || "Unknown Supplier"}
                                {item.invoice_data?.total !== undefined
                                  ? ` • ${item.invoice_data.currency} ${item.invoice_data.total.toFixed(2)}`
                                  : ""}
                              </p>
                            </div>
                            <span className="shrink-0 rounded-full bg-indigo-100 px-2.5 py-0.5 text-xs font-semibold text-indigo-700">
                              Score: {(item.max_score * 100).toFixed(1)}%
                            </span>
                          </div>

                          {item.matched_chunks[0] && (
                            <p className="line-clamp-3 rounded-lg border border-slate-200 bg-white p-2.5 font-mono text-xs text-slate-600">
                              {item.matched_chunks[0].text}
                            </p>
                          )}

                          <div className="flex justify-end">
                            <button
                              type="button"
                              onClick={() => setSelectedDocId(item.document_id)}
                              className="inline-flex items-center gap-1.5 text-xs font-semibold text-indigo-600 hover:text-indigo-800"
                            >
                              <Eye className="h-3.5 w-3.5" />
                              Inspect / Correct
                            </button>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>
          ) : (
            <form
              onSubmit={handleFilterSubmit}
              className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-6"
            >
              <select
                value={filterStatus}
                onChange={(e) => setFilterStatus(e.target.value)}
                className="rounded-xl border border-slate-300 px-3 py-2 text-sm text-slate-800 focus:border-indigo-500 focus:outline-none"
              >
                <option value="">All Statuses</option>
                <option value="PENDING">PENDING</option>
                <option value="PROCESSING">PROCESSING</option>
                <option value="COMPLETED">COMPLETED</option>
                <option value="REQUIRES_REVIEW">REQUIRES_REVIEW</option>
                <option value="FAILED">FAILED</option>
              </select>

              <input
                type="text"
                value={filterSupplier}
                onChange={(e) => setFilterSupplier(e.target.value)}
                placeholder="Supplier name"
                className="rounded-xl border border-slate-300 px-3 py-2 text-sm text-slate-800 focus:border-indigo-500 focus:outline-none"
              />

              <input
                type="text"
                value={filterInvoiceNum}
                onChange={(e) => setFilterInvoiceNum(e.target.value)}
                placeholder="Invoice #"
                className="rounded-xl border border-slate-300 px-3 py-2 text-sm text-slate-800 focus:border-indigo-500 focus:outline-none"
              />

              <input
                type="number"
                step="0.01"
                value={filterMinTotal}
                onChange={(e) => setFilterMinTotal(e.target.value)}
                placeholder="Min total"
                className="rounded-xl border border-slate-300 px-3 py-2 text-sm text-slate-800 focus:border-indigo-500 focus:outline-none"
              />

              <input
                type="number"
                step="0.01"
                value={filterMaxTotal}
                onChange={(e) => setFilterMaxTotal(e.target.value)}
                placeholder="Max total"
                className="rounded-xl border border-slate-300 px-3 py-2 text-sm text-slate-800 focus:border-indigo-500 focus:outline-none"
              />

              <div className="flex gap-2">
                <button
                  type="submit"
                  className="flex-1 rounded-xl bg-indigo-600 px-3 py-2 text-sm font-semibold text-white hover:bg-indigo-700"
                >
                  Apply
                </button>
                <button
                  type="button"
                  onClick={handleResetFilters}
                  className="rounded-xl border border-slate-300 px-3 py-2 text-sm font-medium text-slate-600 hover:bg-slate-50"
                >
                  Reset
                </button>
              </div>
            </form>
          )}
        </section>

        {/* Document List / Table */}
        <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-xs">
          <div className="flex items-center justify-between border-b border-slate-200 px-6 py-4">
            <h2 className="text-base font-semibold text-slate-900">
              Documents ({totalDocs})
            </h2>
          </div>

          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-slate-200 text-sm">
              <thead className="bg-slate-50 text-left text-xs font-semibold uppercase tracking-wide text-slate-500">
                <tr>
                  <th className="px-6 py-3">Document ID</th>
                  <th className="px-6 py-3">Filename</th>
                  <th className="px-6 py-3">Type</th>
                  <th className="px-6 py-3">Status</th>
                  <th className="px-6 py-3">Timestamp</th>
                  <th className="px-6 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 bg-white">
                {loadingDocs && documents.length === 0 ? (
                  <tr>
                    <td
                      colSpan={6}
                      className="px-6 py-12 text-center text-slate-500"
                    >
                      <Loader2 className="mx-auto mb-2 h-6 w-6 animate-spin text-indigo-600" />
                      Loading documents...
                    </td>
                  </tr>
                ) : documents.length === 0 ? (
                  <tr>
                    <td
                      colSpan={6}
                      className="px-6 py-12 text-center text-slate-500"
                    >
                      No documents found. Upload a file above to get started.
                    </td>
                  </tr>
                ) : (
                  documents.map((doc) => (
                    <tr key={doc.document_id} className="hover:bg-slate-50/80">
                      <td className="whitespace-nowrap px-6 py-3.5 font-mono text-xs text-slate-500">
                        {doc.document_id}
                      </td>
                      <td className="px-6 py-3.5">
                        <div className="font-medium text-slate-900">
                          {doc.filename}
                        </div>
                        {doc.invoice_data && (
                          <div className="text-xs text-slate-500">
                            {doc.invoice_data.supplier_name || "Unknown Supplier"}
                            {doc.invoice_data.invoice_number
                              ? ` • #${doc.invoice_data.invoice_number}`
                              : ""}
                            {doc.invoice_data.total !== undefined
                              ? ` • ${doc.invoice_data.currency} ${doc.invoice_data.total.toFixed(2)}`
                              : ""}
                          </div>
                        )}
                      </td>
                      <td className="whitespace-nowrap px-6 py-3.5">
                        <span className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-700">
                          <FileTypeIcon fileType={doc.file_type} />
                          {doc.file_type}
                        </span>
                      </td>
                      <td className="whitespace-nowrap px-6 py-3.5">
                        <StatusBadge status={doc.status} />
                      </td>
                      <td className="whitespace-nowrap px-6 py-3.5 text-xs text-slate-500">
                        {doc.created_at
                          ? new Date(doc.created_at).toLocaleString()
                          : "—"}
                      </td>
                      <td className="whitespace-nowrap px-6 py-3.5 text-right">
                        <div className="inline-flex items-center gap-2">
                          <button
                            type="button"
                            onClick={() => setSelectedDocId(doc.document_id)}
                            className="inline-flex items-center gap-1.5 rounded-lg border border-indigo-200 bg-indigo-50 px-3 py-1.5 text-xs font-semibold text-indigo-700 transition hover:bg-indigo-100"
                          >
                            <Eye className="h-3.5 w-3.5" />
                            Inspect / Correct
                          </button>
                          <button
                            type="button"
                            disabled={retryingId === doc.document_id}
                            onClick={() => handleRetry(doc.document_id)}
                            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 transition hover:bg-slate-100 disabled:opacity-50"
                          >
                            {retryingId === doc.document_id ? (
                              <Loader2 className="h-3.5 w-3.5 animate-spin" />
                            ) : (
                              <RotateCcw className="h-3.5 w-3.5" />
                            )}
                            Retry
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </section>
      </main>

      <DocumentModal
        key={selectedDocId ?? "closed"}
        documentId={selectedDocId}
        onClose={() => setSelectedDocId(null)}
        onUpdated={fetchDocuments}
      />
    </div>
  );
}
