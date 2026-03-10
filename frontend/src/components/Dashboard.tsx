import { useState, useEffect } from 'react';
import {
  Chart as ChartJS,
  CategoryScale,
  LinearScale,
  BarElement,
  LineElement,
  PointElement,
  Legend,
  Tooltip,
} from 'chart.js';
import { fetchFinancials, runDCF, fetchSeedAssumptions, runSensitivity, fetchComps } from '../api/client';
import type {
  FinancialStatement,
  DCFAssumptions,
  DCFOutput,
  SensitivityResponse,
  CompsResponse,
} from '../types/financials';
import { useDebounce } from '../hooks/useDebounce';
import TickerSearch from './TickerSearch';
import AssumptionsPanel from './AssumptionsPanel';
import ValuationSummary from './ValuationSummary';
import ProjectionChart from './ProjectionChart';
import TransparencyTable from './TransparencyTable';
import SensitivityTable from './SensitivityTable';
import CompsPanel from './CompsPanel';

ChartJS.register(
  CategoryScale,
  LinearScale,
  BarElement,
  LineElement,
  PointElement,
  Legend,
  Tooltip
);

const DEFAULT_ASSUMPTIONS: DCFAssumptions = {
  revenue_growth_rate: 0.06,
  revenue_growth_terminal: 0.025,
  ebit_margin_base: null,
  ebit_margin_terminal: 0.28,
  tax_rate: 0.16,
  wacc: 0.09,
  dna_percent_revenue: 0.023,
  capex_percent_revenue: 0.024,
  nwc_percent_revenue: 0.010,
  shares_outstanding: 0,
};

export default function Dashboard() {
  const [ticker, setTicker] = useState('');
  const [fiscalYear, setFiscalYear] = useState(2024);
  const [historical, setHistorical] = useState<FinancialStatement | null>(null);
  const [assumptions, setAssumptions] = useState<DCFAssumptions>(
    DEFAULT_ASSUMPTIONS
  );
  const [dcfOutput, setDcfOutput] = useState<DCFOutput | null>(null);
  const [sensitivityData, setSensitivityData] = useState<SensitivityResponse | null>(null);
  const [sensitivityLoading, setSensitivityLoading] = useState(false);
  const [compsData, setCompsData] = useState<CompsResponse | null>(null);
  const [compsLoading, setCompsLoading] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  const debouncedAssumptions = useDebounce(assumptions, 400);

  // Fetch financials when user searches
  const handleSearch = async (searchTicker: string, year: number) => {
    setTicker(searchTicker);
    setFiscalYear(year);
    setLoading(true);
    setError('');
    setDcfOutput(null);
    setSensitivityData(null);
    setCompsData(null);

    try {
      const [data, seeded] = await Promise.all([
        fetchFinancials(searchTicker, year),
        fetchSeedAssumptions(searchTicker, year),
      ]);
      setHistorical(data);
      setAssumptions(prev => ({ ...prev, ...seeded }));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to fetch financials');
    } finally {
      setLoading(false);
    }
  };

  // Trigger DCF when debounced assumptions change
  useEffect(() => {
    if (!ticker || assumptions.shares_outstanding === 0) {
      return;
    }
    if (debouncedAssumptions.shares_outstanding <= 0) return;

    const runDcfModel = async () => {
      setLoading(true);
      setError('');

      try {
        const output = await runDCF(ticker, debouncedAssumptions, fiscalYear);
        setDcfOutput(output);

        // Fire sensitivity ONLY on first run per ticker
        if (sensitivityData === null) {
          setSensitivityLoading(true);
          try {
            const sens = await runSensitivity(ticker, debouncedAssumptions, fiscalYear);
            setSensitivityData(sens);
          } catch {
            // Non-fatal
          } finally {
            setSensitivityLoading(false);
          }
        }

        // Fire comps ONLY on first run per ticker (trailing multiples don't change with assumptions)
        if (compsData === null) {
          setCompsLoading(true);
          try {
            const compsResult = await fetchComps(ticker, fiscalYear);
            setCompsData(compsResult);
          } catch {
            // Non-fatal
          } finally {
            setCompsLoading(false);
          }
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : 'DCF engine failed');
      } finally {
        setLoading(false);
      }
    };

    runDcfModel();
  }, [debouncedAssumptions, ticker, fiscalYear, assumptions.shares_outstanding, sensitivityData]);

  const handleRecalculateSensitivity = async () => {
    if (!ticker) return;
    setSensitivityLoading(true);
    try {
      const sens = await runSensitivity(ticker, assumptions, fiscalYear);
      setSensitivityData(sens);
    } catch {
      // Non-fatal
    } finally {
      setSensitivityLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-gray-950 p-8">
      <div className="max-w-7xl mx-auto">
        <div className="border-l-4 border-l-blue-600 pl-4 mb-8">
          <h1 className="text-4xl font-bold text-white">
            DCF Valuation Engine
          </h1>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-3 gap-8">
          {/* Left column: Inputs */}
          <div className="lg:col-span-1 space-y-6">
            <TickerSearch onSearch={handleSearch} loading={loading} />
            <AssumptionsPanel
              assumptions={assumptions}
              onChange={setAssumptions}
              loading={loading && !!dcfOutput}
            />
          </div>

          {/* Right column: Results */}
          <div className="lg:col-span-2 space-y-6">
            {error && (
              <div className="p-4 bg-red-900/40 border border-red-700 rounded-lg">
                <p className="text-red-300">{error}</p>
              </div>
            )}

            {loading && !historical && (
              <div className="flex flex-col gap-3 mt-4">
                <div className="h-4 bg-gray-800 rounded-md animate-pulse" />
                <div className="h-4 bg-gray-800 rounded-md animate-pulse" />
                <div className="h-8 bg-gray-800 rounded-md animate-pulse" />
              </div>
            )}

            {dcfOutput && (
              <>
                <ValuationSummary output={dcfOutput} />
                <ProjectionChart output={dcfOutput} fiscalYear={fiscalYear} />

                {sensitivityLoading && !sensitivityData && (
                  <div className="bg-gray-900 p-6 rounded-lg">
                    <div className="h-4 bg-gray-800 rounded-md animate-pulse mb-2 w-48" />
                    <div className="h-32 bg-gray-800 rounded-md animate-pulse" />
                  </div>
                )}
                {sensitivityData && (
                  <SensitivityTable
                    data={sensitivityData}
                    loading={sensitivityLoading}
                    onRecalculate={handleRecalculateSensitivity}
                  />
                )}

                {(compsLoading || compsData !== null) && (
                  <CompsPanel comps={compsData} loading={compsLoading} />
                )}
              </>
            )}

            {historical && (
              <TransparencyTable statement={historical} />
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
