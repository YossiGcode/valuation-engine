import { Chart } from 'react-chartjs-2';
import type { ChartData, ChartOptions } from 'chart.js';
import type { DCFOutput } from '../types/financials';

type MixedChartType = 'bar' | 'line';

interface ProjectionChartProps {
  output: DCFOutput;
  fiscalYear: number;
}

export default function ProjectionChart({
  output,
  fiscalYear,
}: ProjectionChartProps) {
  // Generate labels for 5 fiscal years
  const labels = Array.from({ length: 5 }, (_, i) => `FY${fiscalYear + i + 1}`);

  const revenues = output.projected_revenues ?? [];
  const ufcf = output.projected_ufcf ?? [];

  const data: ChartData<MixedChartType, number[], string> = {
    labels,
    datasets: [
      {
        type: 'bar' as const,
        label: 'Projected Revenue',
        data: revenues,
        backgroundColor: 'rgba(59, 130, 246, 0.7)',
        borderColor: 'rgb(59, 130, 246)',
        borderWidth: 1,
        yAxisID: 'y',
      },
      {
        type: 'line' as const,
        label: 'Projected UFCF',
        data: ufcf,
        borderColor: 'rgb(34, 197, 94)',
        backgroundColor: 'rgba(34, 197, 94, 0.1)',
        borderWidth: 2,
        pointRadius: 4,
        pointBackgroundColor: 'rgb(34, 197, 94)',
        tension: 0.4,
        yAxisID: 'y1',
      },
    ],
  };

  const options: ChartOptions<MixedChartType> = {
    // @ts-ignore
    backgroundColor: 'transparent',
    responsive: true,
    interaction: {
      mode: 'index' as const,
      intersect: false,
    },
    scales: {
      y: {
        type: 'linear' as const,
        display: true,
        position: 'left' as const,
        title: {
          display: true,
          text: 'Revenue ($)',
        },
        grid: { color: '#1f2937' },
      },
      y1: {
        type: 'linear' as const,
        display: true,
        position: 'right' as const,
        title: {
          display: true,
          text: 'UFCF ($)',
        },
        grid: {
          drawOnChartArea: false,
          color: '#1f2937',
        },
      },
    },
    plugins: {
      legend: {
        display: true,
        position: 'top' as const,
      },
      tooltip: {
        backgroundColor: '#111827',
        borderColor: '#374151',
        borderWidth: 1,
        titleColor: '#d1d5db',
        bodyColor: '#9ca3af',
        padding: 10,
        callbacks: {
          label: function (context) {
            const value = context.parsed.y;
            return `${context.dataset.label}: $${value.toLocaleString('en-US', {
              maximumFractionDigits: 0,
            })}`;
          },
        },
      },
    },
  };

  return (
    <div className="bg-gray-900 p-6 rounded-lg">
      <h2 className="text-lg font-semibold text-white mb-4">
        5-Year Projections
      </h2>
      <div className="min-h-[280px]">
        <Chart type="bar" data={data} options={options} />
      </div>
    </div>
  );
}
