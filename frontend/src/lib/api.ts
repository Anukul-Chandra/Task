import axios from "axios";

const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_URL?.trim() || "http://localhost:8005";

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  headers: {
    "Content-Type": "application/json",
  },
});

export type DocumentStatus =
  | "PENDING"
  | "PROCESSING"
  | "COMPLETED"
  | "FAILED"
  | "REQUIRES_REVIEW";

export interface LineItem {
  description: string;
  quantity: number | null;
  unit_price: number | null;
  amount: number;
}

export interface InvoiceData {
  invoice_number: string | null;
  invoice_date: string | null;
  supplier_name: string | null;
  customer_name: string | null;
  subtotal: number | null;
  tax: number | null;
  total: number;
  currency: string;
  line_items: LineItem[];
}

export interface DocumentUploadResponse {
  id: string;
  filename: string;
  file_type: string;
  status: DocumentStatus;
  created_at: string;
}

export interface DocumentStatusResponse {
  id: string;
  filename: string;
  file_type: string;
  status: DocumentStatus;
  error_message?: string | null;
  total_chunks?: number | null;
  created_at?: string | null;
  updated_at?: string | null;
}

export interface ValidationReport {
  id?: string;
  document_id?: string;
  is_valid: boolean;
  requires_review: boolean;
  passed: boolean;
  errors: string[];
  warnings: string[];
  checks_performed: Record<string, boolean | string>;
  validated_at?: string | null;
}

export interface DocumentResultResponse {
  document: DocumentStatusResponse;
  extraction: {
    id: string;
    document_id: string;
    invoice_data: InvoiceData;
    is_manually_corrected: boolean;
    extracted_at?: string | null;
  } | null;
  validation: ValidationReport | null;
}

export interface DocumentChunk {
  id: string;
  document_id: string;
  chunk_index: number;
  text: string;
}

export interface DocumentChunksResponse {
  document_id: string;
  total_chunks: number;
  chunks: DocumentChunk[];
}

export interface CorrectionResponse {
  document_id: string;
  status: DocumentStatus;
  extraction: {
    id: string;
    document_id: string;
    invoice_data: InvoiceData;
    is_manually_corrected: boolean;
    updated_at: string;
  };
  validation: ValidationReport;
}

export interface RetryResponse {
  message: string;
  document_id: string;
  status: DocumentStatus;
}

export interface FilterSearchParams {
  status?: string;
  supplier_name?: string;
  invoice_number?: string;
  min_total?: number;
  max_total?: number;
  start_date?: string;
  end_date?: string;
  query?: string;
  limit?: number;
  skip?: number;
}

export interface FilteredDocumentItem {
  document_id: string;
  filename: string;
  file_type: string;
  status: DocumentStatus;
  created_at?: string | null;
  invoice_data?: InvoiceData | null;
}

export interface FilterSearchResponse {
  total: number;
  limit: number;
  skip: number;
  results: FilteredDocumentItem[];
}

export interface MatchedChunk {
  chunk_index: number;
  text: string;
  score: number;
}

export interface SemanticDocumentResult {
  document_id: string;
  filename: string;
  file_type: string;
  status: DocumentStatus;
  max_score: number;
  matched_chunks: MatchedChunk[];
  invoice_data?: InvoiceData | null;
}

export interface SemanticSearchResponse {
  query: string;
  top_k: number;
  min_score: number;
  total: number;
  results: SemanticDocumentResult[];
}

export interface HealthResponse {
  status: string;
  mongodb: boolean;
  redis: boolean;
}

export async function checkHealth(): Promise<HealthResponse> {
  const { data } = await apiClient.get<HealthResponse>("/health");
  return data;
}

export async function uploadDocument(
  file: File
): Promise<DocumentUploadResponse> {
  const formData = new FormData();
  formData.append("file", file);
  const { data } = await apiClient.post<DocumentUploadResponse>(
    "/api/documents/upload",
    formData,
    {
      headers: {
        "Content-Type": "multipart/form-data",
      },
    }
  );
  return data;
}

export async function getDocumentStatus(
  id: string
): Promise<DocumentStatusResponse> {
  const { data } = await apiClient.get<DocumentStatusResponse>(
    `/api/documents/${id}/status`
  );
  return data;
}

export async function getDocumentResult(
  id: string
): Promise<DocumentResultResponse> {
  const { data } = await apiClient.get<DocumentResultResponse>(
    `/api/documents/${id}/result`
  );
  return data;
}

export async function getDocumentChunks(
  id: string
): Promise<DocumentChunksResponse> {
  const { data } = await apiClient.get<DocumentChunksResponse>(
    `/api/documents/${id}/chunks`
  );
  return data;
}

export async function correctDocument(
  id: string,
  payload: Partial<InvoiceData>
): Promise<CorrectionResponse> {
  const { data } = await apiClient.put<CorrectionResponse>(
    `/api/documents/${id}/correct`,
    payload
  );
  return data;
}

export async function retryDocument(id: string): Promise<RetryResponse> {
  const { data } = await apiClient.post<RetryResponse>(
    `/api/documents/${id}/retry`
  );
  return data;
}

export async function filterDocuments(
  params: FilterSearchParams = {}
): Promise<FilterSearchResponse> {
  const cleanedParams = Object.fromEntries(
    Object.entries(params).filter(
      ([, v]) => v !== undefined && v !== null && v !== ""
    )
  );
  const { data } = await apiClient.get<FilterSearchResponse>(
    "/api/search/filter",
    { params: cleanedParams }
  );
  return data;
}

export async function semanticSearch(
  query: string,
  top_k = 5,
  min_score = 0.2
): Promise<SemanticSearchResponse> {
  const { data } = await apiClient.post<SemanticSearchResponse>(
    "/api/search/semantic",
    { query, top_k, min_score }
  );
  return data;
}
