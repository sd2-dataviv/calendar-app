/**
 * Base URL of the REST API. Relative ("/api/v1") when the site and API share one address,
 * as they do behind the WorkflowHub gateway; absolute in local development.
 */
export const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api/v1").replace(/\/$/, "");
