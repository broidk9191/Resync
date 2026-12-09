import { useEffect, useState } from "react";
import { compareEstimates, fetchHealth } from "./api";
import { ReportStep } from "./components/ReportStep";
import { Stepper, type Step } from "./components/Stepper";
import { SupplementStep, initialSelections } from "./components/SupplementStep";
import { UploadStep } from "./components/UploadStep";
import type { AIReview, ClaimInfo, Comparison, Health, ReadingMode, SelectionState } from "./types";

const EMPTY_CLAIM: ClaimInfo = {
  carrier: "",
  claim_number: "",
  insured_name: "",
  property_address: "",
  date_of_loss: "",
  contractor_company: "",
  contractor_contact: "",
};

export default function App() {
  const [step, setStep] = useState<Step>("upload");
  const [contractor, setContractor] = useState<File | null>(null);
  const [adjuster, setAdjuster] = useState<File | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [data, setData] = useState<Comparison | null>(null);
  const [selections, setSelections] = useState<Record<string, SelectionState>>({});
  const [claimInfo, setClaimInfo] = useState<ClaimInfo>(EMPTY_CLAIM);
  const [health, setHealth] = useState<Health | null>(null);
  const [mode, setMode] = useState<ReadingMode>("auto");

  useEffect(() => {
    fetchHealth().then(setHealth);
  }, []);
  const aiAvailable = !!health?.ai_available;

  const compare = async () => {
    if (!contractor || !adjuster) return;
    setError(null);
    setStep("compare");
    try {
      const result = await compareEstimates(contractor, adjuster, aiAvailable ? mode : "standard");
      setData(result);
      setSelections(initialSelections(result.rows));
      setStep("report");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Something went wrong.");
      setStep("upload");
    }
  };

  const restart = () => {
    setStep("upload");
    setData(null);
    setContractor(null);
    setAdjuster(null);
    setSelections({});
    setClaimInfo(EMPTY_CLAIM);
  };

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <img src="/favicon.svg" alt="" width={28} height={28} />
          <span className="brand-name">Resync</span>
          <span className="brand-tagline">Every line item. Every dollar. In minutes.</span>
        </div>
        <span className="badge badge-muted">MVP</span>
      </header>
      <main className="container">
        <Stepper current={step} />
        {step === "upload" && (
          <UploadStep
            contractor={contractor}
            adjuster={adjuster}
            setContractor={setContractor}
            setAdjuster={setAdjuster}
            onCompare={compare}
            error={error}
            aiAvailable={aiAvailable}
            aiModel={health?.ai_model ?? null}
            mode={mode}
            setMode={setMode}
          />
        )}
        {step === "compare" && (
          <section className="card center" aria-live="polite">
            <div className="spinner" aria-hidden />
            <h2>Comparing estimates…</h2>
            <p className="muted">Reading both PDFs, matching line items and calculating differences.</p>
            {aiAvailable && mode !== "standard" && (
              <p className="muted small">
                {mode === "ai"
                  ? "AI is reading every page. Long or scanned estimates can take one to three minutes."
                  : "If an estimate can't be read exactly by the standard parser, AI reads it instead. This can take one to three minutes."}
              </p>
            )}
          </section>
        )}
        {step === "report" && data && (
          <ReportStep
            data={data}
            aiAvailable={aiAvailable}
            onAIReview={(review: AIReview) => setData({ ...data, ai_review: review })}
            onNext={() => setStep("supplement")}
            onRestart={restart}
          />
        )}
        {step === "supplement" && data && (
          <SupplementStep
            data={data}
            selections={selections}
            setSelections={setSelections}
            claimInfo={claimInfo}
            setClaimInfo={setClaimInfo}
            onBack={() => setStep("report")}
          />
        )}
      </main>
      <footer className="footer muted small">
        Resync MVP · Compares estimates and drafts supplement requests for contractor review. Resync does not contact
        insurers, file claims or guarantee payment.
      </footer>
    </div>
  );
}
