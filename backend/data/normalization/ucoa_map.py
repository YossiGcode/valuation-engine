# Unified Chart of Accounts (UCoA) Baseline Mapping
# Maps all financial statement line items to standardized keys

UCOA_BASELINE = {
    # Income Statement (14)
    "Revenue": [
        "Revenues",
        "SalesRevenueNet",
        "SalesRevenueGoodsNet",
        "SalesRevenueServicesNet",
        "OperatingRevenues",
        "RevenueFromContractWithCustomerExcludingAssessedTax"
    ],
    "CostOfRevenue": [
        "CostOfGoodsAndServicesSold",
        "CostOfRevenue",
        "CostOfGoodsSold",
        "CostOfServices"
    ],
    "GrossProfit": ["GrossProfit"],
    "RnDExpense": [
        "ResearchAndDevelopmentExpense",
        "ResearchAndDevelopmentExpenseSoftwareExcludingAcquiredInProcessCost"
    ],
    "SGAExpense": [
        "SellingGeneralAndAdministrativeExpense",
        "GeneralAndAdministrativeExpense"
    ],
    "OtherOperatingExpense": [
        "RestructuringCharges",
        "RestructuringAndRelatedCostIncurredCost",
        "OtherOperatingIncomeExpenseNet",
        "OtherCostAndExpenseOperating",
        "BusinessExitCosts",
        "OtherExpenses"
    ],
    "OperatingIncome_EBIT": ["OperatingIncomeLoss"],
    "InterestExpense": [
        "InterestAndDebtExpense",
        "InterestExpenseDebt",
        "InterestExpenseNonoperating",
        "InterestExpense",
        "InterestAndDebtExpense"
    ],
    "InterestIncome": [
        "InterestIncomeOther",
        "InterestIncomeOperating",
        "InvestmentIncomeInterestAndDividend",
        "InvestmentIncomeNet",
        "InvestmentIncomeInterest",
        "InterestAndDividendIncomeOperating"
    ],
    "OtherNonOperatingIncome": [
        "NonoperatingIncomeExpense",
        "OtherNonoperatingIncomeExpense"
    ],
    "PreTaxIncome": [
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments",
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest"
    ],
    "IncomeTaxExpense": [
        "IncomeTaxExpenseBenefit",
        "IncomeTaxExpensesBenefit"
    ],
    "NetIncome": ["NetIncomeLoss", "ProfitLoss"],
    "EPS_Diluted": [
        "EarningsPerShareDiluted",
        "NetIncomeLossPerOutstandingMaturityShareDiluted"
    ],
    "SharesOutstanding": [
        "WeightedAverageNumberOfDilutedSharesOutstanding",
        "CommonStockSharesOutstanding",
        "CommonSharesOutstanding",
        "WeightedAverageNumberOfSharesOutstandingDiluted"
    ],

    # Balance Sheet (20)
    "Cash": [
        "CashAndCashEquivalentsAtCarryingValue",
        "CashCashEquivalentsAndShortTermInvestments",
        "CashAndDueFromBanks"
    ],
    "ShortTermInvestments": [
        "ShortTermInvestments",
        "AvailableForSaleSecuritiesCurrent",
        "MarketableSecuritiesCurrent",        # AAPL primary tag — $165B in FY2024
        "AvailableForSaleSecurities",
        "DebtSecuritiesCurrentAvailableForSale"
    ],
    "AccountsReceivable": [
        "AccountsReceivableNetCurrent",
        "ReceivablesNetCurrent"
    ],
    "Inventory": [
        "InventoryNet",
        "InventoryGross",
        "EnergyRelatedInventory"
    ],
    "OtherCurrentAssets": [
        "PrepaidExpenseAndOtherAssetsCurrent",
        "OtherAssetsCurrent"
    ],
    "TotalCurrentAssets": ["AssetsCurrent"],
    "PPE_Net": [
        "PropertyPlantAndEquipmentNet",
        "PropertyPlantAndEquipmentAndFinanceLeaseRightOfUseAssetAfterAccumulatedDepreciationAndAmortization"
    ],
    "Goodwill": ["Goodwill"],
    "IntangibleAssets": [
        "FiniteLivedIntangibleAssetsNet",
        "IndefiniteLivedIntangibleAssetsExcludingGoodwill",
        "IntangibleAssetsNetExcludingGoodwill",
        "FiniteLivedIntangibleAssetsNet"
    ],
    "OtherNonCurrentAssets": ["OtherAssetsNoncurrent"],
    "TotalAssets": ["Assets"],
    "AccountsPayable": ["AccountsPayableTradeCurrent", "AccountsPayableCurrent"],
    "ShortTermDebt": [
        "NotesPayableCurrent",
        "ShortTermBorrowings",
        "LongTermDebtCurrent",
        "CommercialPaper",
        "DebtCurrent"
    ],
    "OtherCurrentLiabilities": [
        "AccruedLiabilitiesCurrent",
        "OtherAccruedLiabilitiesCurrent",
        "OtherAccruedLiabilitiesCurrent",
        "OtherLiabilitiesCurrent"
    ],
    "TotalCurrentLiabilities": ["LiabilitiesCurrent"],
    "LongTermDebt": [
        "LongTermDebtNoncurrent",
        "LongTermDebt",
        "LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities",
        "LongTermDebtAndCapitalLeaseObligations"
    ],
    "DeferredRevenue": [
        "DeferredRevenueCurrent",
        "ContractWithCustomerLiabilityCurrent"
    ],
    "OtherNonCurrentLiabilities": [
        "OtherLiabilitiesNoncurrent",
        "DeferredTaxAndOtherLiabilitiesNoncurrent"
    ],
    "TotalLiabilities": ["Liabilities"],
    "TotalEquity": [
        "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
        "StockholdersEquity"
    ],
    "TemporaryEquity": [
        "TemporaryEquity",
        "RedeemablePreferredStock",
        "RedeemableNoncontrollingInterest"
    ],

    # Cash Flow Statement (11)
    # NOTE: NetIncome_CFS is a read-through alias of NetIncome from the IS.
    # The normalization layer must enforce this link — it must never hold an
    # independent value.
    "NetIncome_CFS": ["NetIncomeLoss", "ProfitLoss"],
    "DnA": [
        "DepreciationAmortizationAndOther",
        "DepreciationDepletionAndAmortization",
        "Depreciation",
        "DepreciationAmortizationAndAccretionNet",
        "DepreciationAndAmortization"
    ],
    "StockBasedCompensation": [
        "ShareBasedCompensation",
        "AllocatedShareBasedCompensationExpense",
        "EmployeeBenefitsAndShareBasedCompensation"
    ],
    "ChangesInWorkingCapital": [
        "IncreaseDecreaseInOperatingAssets",
        "IncreaseDecreaseInOperatingCapital",
        "IncreaseDecreaseInOperatingLiabilities",
        "IncreaseDecreaseInAccountsReceivable",
        "IncreaseDecreaseInInventory",
        "IncreaseDecreaseInAccountsPayable"
    ],
    "CFO": ["NetCashProvidedByUsedInOperatingActivities"],
    "Capex": [
        "PaymentsToAcquirePropertyPlantAndEquipment",
        "PaymentsToAcquireProductiveAssets"
    ],
    "OtherInvestingActivities": [
        "PaymentsForProceedsFromOtherInvestingActivities",
        "PaymentsToAcquireBusinessesNetOfCashAcquired"
    ],
    "CFI": ["NetCashProvidedByUsedInInvestingActivities"],
    "DebtIssuanceRepayment": [
        "ProceedsFromIssuanceOfDebt",
        "ProceedsFromIssuanceOfLongTermDebt",
        "RepaymentsOfDebt",
        "RepaymentsOfLongTermDebt",
        "ProceedsFromRepaymentsOfDebt"
    ],
    "DividendsPaid": [
        "PaymentsOfOrdinaryDividends",
        "PaymentsOfDividends",
        "PaymentsOfDividendsCommonStock",
        "CashDividendsPaid"
    ],
    "CFF": ["NetCashProvidedByUsedInFinancingActivities"]
}

# CRITICAL NOTES:
# 1. NetIncome_CFS is a read-through alias of NetIncome from the IS.
#    The normalization layer must enforce this link — it must never hold an
#    independent value.
# 2. EPS_Diluted type = "calculated" if DilutedSharesOutstanding is present
#    in the filing. type = "reported" only if raw XBRL is the sole source.
#    Never allow both simultaneously.
# 3. DATA-015 (JNJ OperatingIncome_EBIT): OperatingIncomeLoss tag was discontinued
#    after Kenvue spin-off restructuring (FY2014 was last 10-K entry). No alternative
#    tag available. Zero is permanent structural gap — do not attempt to fix.
