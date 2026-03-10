import type { FinancialStatement, DCFAssumptions, DCFOutput, APIError, SensitivityResponse, CompsResponse } from '../types/financials';

const BASE = '/api/v1';

const handleApiError = async (res: Response, fallbackMessage: string): Promise<never> => {
  const err = await res.json().catch(() => ({ detail: res.statusText }));
  throw new Error((err as APIError).detail ?? fallbackMessage);
};

export const fetchFinancials = async (
  ticker: string,
  fiscalYear: number = 2024
): Promise<FinancialStatement> => {
  const res = await fetch(`${BASE}/financials/${ticker.toUpperCase()}?fiscal_year=${fiscalYear}`);
  if (!res.ok) {
    await handleApiError(res, 'Failed to fetch financials');
  }
  return res.json() as Promise<FinancialStatement>;
};

export const runDCF = async (
  ticker: string,
  assumptions: DCFAssumptions,
  fiscalYear: number = 2024
): Promise<DCFOutput> => {
  const res = await fetch(`${BASE}/dcf/${ticker.toUpperCase()}?fiscal_year=${fiscalYear}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(assumptions),
  });
  if (!res.ok) {
    await handleApiError(res, 'DCF engine failed');
  }
  return res.json() as Promise<DCFOutput>;
};

export const fetchSeedAssumptions = async (
  ticker: string,
  fiscalYear: number = 2024
): Promise<Partial<DCFAssumptions>> => {
  const res = await fetch(
    `${BASE}/seed-assumptions/${ticker.toUpperCase()}?fiscal_year=${fiscalYear}`
  );
  if (!res.ok) {
    await handleApiError(res, 'Failed to fetch seed assumptions');
  }
  return res.json() as Promise<Partial<DCFAssumptions>>;
};

export const runSensitivity = async (
  ticker: string,
  assumptions: DCFAssumptions,
  fiscalYear: number = 2024
): Promise<SensitivityResponse> => {
  const res = await fetch(
    `${BASE}/sensitivity/${ticker.toUpperCase()}?fiscal_year=${fiscalYear}`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ base_assumptions: assumptions }),
    }
  );
  if (!res.ok) await handleApiError(res, 'Sensitivity analysis failed');
  return res.json();
};

export const fetchComps = async (
  ticker: string,
  fiscalYear: number = 2024
): Promise<CompsResponse> => {
  const res = await fetch(`${BASE}/comps/${ticker.toUpperCase()}?fiscal_year=${fiscalYear}`);
  if (!res.ok) {
    await handleApiError(res, 'Failed to fetch comps');
  }
  return res.json() as Promise<CompsResponse>;
};
