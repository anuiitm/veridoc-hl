import { useState, useEffect } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { ArrowLeft, CheckCircle, XCircle, AlertCircle, FileText, ChevronRight } from 'lucide-react';

export default function UserCaseView({ user }) {
  const { caseId } = useParams();
  const navigate = useNavigate();
  const [caseData, setCaseData] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    fetch(`/api/cases/${caseId}`, {
      headers: { 'Authorization': `Bearer ${localStorage.getItem('hl_token')}` }
    })
    .then(r => r.json())
    .then(data => {
      setCaseData(data);
      setLoading(false);
    })
    .catch(() => setLoading(false));
  }, [caseId]);

  if (loading) {
    return <div className="flex justify-center p-12"><div className="w-8 h-8 rounded-full border-4 border-cyan-200 border-t-cyan-600 animate-spin" /></div>;
  }

  if (!caseData) {
    return <div className="p-8 text-center text-red-500">Case not found.</div>;
  }

  const checklistItems = caseData.evaluation?.items || [];
  
  return (
    <div className="flex h-[calc(100vh-80px)] overflow-hidden">
      {/* Left side: Documents */}
      <div className="w-1/2 border-r border-gray-200 bg-gray-100 p-4 overflow-y-auto flex flex-col">
        <div className="bg-white rounded-xl shadow-sm border border-gray-200 flex-1 p-6 flex flex-col items-center justify-center text-gray-400">
          <FileText className="w-16 h-16 mb-4 opacity-50" />
          <p>Select a checkpoint to view its source document</p>
          <p className="text-sm mt-2">Document viewer will render here</p>
        </div>
      </div>

      {/* Right side: Checklist */}
      <div className="w-1/2 bg-white overflow-y-auto">
        <div className="p-6 border-b border-gray-100 flex items-center justify-between sticky top-0 bg-white z-10">
          <div className="flex items-center gap-4">
            <button onClick={() => navigate('/user')} className="p-2 hover:bg-gray-100 rounded-full transition-colors">
              <ArrowLeft className="w-5 h-5 text-gray-600" />
            </button>
            <div>
              <h2 className="text-2xl font-bold text-gray-900">{caseId}</h2>
              <p className="text-sm text-gray-500">{caseData.status === 'review' ? 'Awaiting Maker Review' : caseData.status}</p>
            </div>
          </div>
        </div>

        <div className="p-6 space-y-4">
          <h3 className="text-lg font-bold text-gray-900 mb-4">Verification Checklist</h3>
          
          {checklistItems.length === 0 ? (
            <div className="text-center p-8 text-gray-500">No checklist items found for this case.</div>
          ) : (
            checklistItems.map(item => (
              <div key={item.id} className="border border-gray-100 rounded-xl p-4 shadow-sm hover:border-cyan-200 transition-colors cursor-pointer">
                <div className="flex items-start gap-4">
                  <div className="mt-1">
                    {item.status === 'pass' && <CheckCircle className="w-5 h-5 text-emerald-500" />}
                    {item.status === 'fail' && <XCircle className="w-5 h-5 text-red-500" />}
                    {item.status === 'manual_review' && <AlertCircle className="w-5 h-5 text-amber-500" />}
                    {!item.status && <div className="w-5 h-5 rounded-full border-2 border-gray-200" />}
                  </div>
                  <div className="flex-1">
                    <h4 className="font-semibold text-gray-900 text-base">{item.title || item.id}</h4>
                    <p className="text-sm text-gray-500 mt-1">{item.finding || 'Pending AI evaluation'}</p>
                  </div>
                  <ChevronRight className="w-5 h-5 text-gray-400" />
                </div>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
