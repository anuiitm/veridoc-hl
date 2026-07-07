import { useState } from 'react';
import { Upload, X, FileText, CheckCircle2, AlertCircle } from 'lucide-react';
import { useNavigate } from 'react-router-dom';

const DOC_TYPES = [
  { key: 'technical', label: 'Technical / valuation report' },
  { key: 'legal', label: 'Legal & search report (TSR/LSR)' },
  { key: 'sanction', label: 'Sanction letter' },
  { key: 'loan_agreement', label: 'Loan agreement' },
  { key: 'insurance', label: 'Insurance policy' },
  { key: 'drl', label: 'Disbursement request letter' },
  { key: 'affidavit', label: 'Affidavit' },
  { key: 'rcu', label: 'RCU report' },
  { key: 'fi', label: 'Field Investigation (FI)' },
  { key: 'enduse', label: 'End-use declaration' },
];

export default function CreateCaseModal({ isOpen, onClose, onCaseCreated }) {
  const [loanNumber, setLoanNumber] = useState('');
  const [files, setFiles] = useState([]); // { file, docKey }
  const [uploading, setUploading] = useState(false);
  const [progress, setProgress] = useState(0);
  const [error, setError] = useState(null);
  
  if (!isOpen) return null;

  const handleFileSelect = (e) => {
    const selectedFiles = Array.from(e.target.files);
    // Auto-assign the first available doc type if possible
    const newFiles = selectedFiles.map(file => ({
      file,
      docKey: 'technical' // Default, user can change it
    }));
    setFiles([...files, ...newFiles]);
  };

  const removeFile = (index) => {
    setFiles(files.filter((_, i) => i !== index));
  };

  const updateFileDocKey = (index, docKey) => {
    const newFiles = [...files];
    newFiles[index].docKey = docKey;
    setFiles(newFiles);
  };

  const handleSubmit = async () => {
    if (files.length === 0 || !loanNumber.trim()) {
      setError('Please provide a Loan Number and select at least one document.');
      return;
    }
    setUploading(true);
    setError(null);
    setProgress(10); // Creating case...
    
    try {
      // 1. Create Case
      const caseRes = await fetch('/api/cases', {
        method: 'POST',
        headers: { 
          'Authorization': `Bearer ${localStorage.getItem('hl_token')}`,
          'Content-Type': 'application/json'
        },
        body: JSON.stringify({ loan_number: loanNumber.trim() })
      });
      if (!caseRes.ok) throw new Error('Failed to create case');
      const { case_id } = await caseRes.json();
      
      setProgress(30);

      // 2. Upload Files
      for (let i = 0; i < files.length; i++) {
        const formData = new FormData();
        formData.append('file', files[i].file);
        
        const uploadRes = await fetch(`/api/cases/${case_id}/files/${files[i].docKey}`, {
          method: 'POST',
          headers: { 'Authorization': `Bearer ${localStorage.getItem('hl_token')}` },
          body: formData
        });
        
        if (!uploadRes.ok) {
          throw new Error(`Failed to upload ${files[i].file.name}`);
        }
        
        setProgress(30 + Math.floor((i + 1) / files.length * 40));
      }

      // 3. Trigger indexing/evaluation
      setProgress(80);
      const indexRes = await fetch(`/api/cases/${case_id}/index`, {
        method: 'POST',
        headers: { 'Authorization': `Bearer ${localStorage.getItem('hl_token')}` }
      });
      
      if (!indexRes.ok) {
        throw new Error('Failed to start document processing pipeline');
      }

      setProgress(100);
      onCaseCreated(case_id);
      
    } catch (err) {
      setError(err.message);
      setUploading(false);
    }
  };

  return (
    <div className="fixed inset-0 bg-gray-900/50 backdrop-blur-sm z-50 flex items-center justify-center p-4">
      <div className="bg-white rounded-2xl shadow-xl w-full max-w-2xl overflow-hidden flex flex-col max-h-[90vh]">
        
        {/* Header */}
        <div className="flex items-center justify-between p-6 border-b border-gray-100">
          <h2 className="text-xl font-bold text-gray-900">Create New Case</h2>
          {!uploading && (
            <button onClick={onClose} className="p-2 hover:bg-gray-100 rounded-full transition-colors text-gray-500">
              <X className="w-5 h-5" />
            </button>
          )}
        </div>

        {/* Body */}
        <div className="p-6 overflow-y-auto flex-1">
          {error && (
            <div className="mb-6 p-4 bg-red-50 border border-red-200 rounded-xl flex items-start gap-3 text-red-700">
              <AlertCircle className="w-5 h-5 shrink-0 mt-0.5" />
              <p className="text-sm font-medium">{error}</p>
            </div>
          )}

          {!uploading ? (
            <div className="space-y-6">
              {/* Loan Number Input */}
              <div>
                <label className="block text-sm font-semibold text-gray-900 mb-2">Loan Number / Case ID</label>
                <input 
                  type="text" 
                  value={loanNumber}
                  onChange={(e) => setLoanNumber(e.target.value)}
                  placeholder="e.g. HL-2023-9912"
                  className="w-full border-gray-200 rounded-xl focus:border-cyan-500 focus:ring-cyan-500"
                />
              </div>

              {/* Upload Zone */}
              <div className="border-2 border-dashed border-cyan-200 rounded-xl bg-cyan-50/50 hover:bg-cyan-50 transition-colors p-8 text-center relative">
                <input 
                  type="file" 
                  multiple 
                  accept="application/pdf"
                  onChange={handleFileSelect}
                  className="absolute inset-0 w-full h-full opacity-0 cursor-pointer"
                />
                <Upload className="w-10 h-10 text-cyan-500 mx-auto mb-3" />
                <p className="text-sm font-medium text-gray-900 mb-1">Click or drag PDF files here</p>
                <p className="text-xs text-gray-500">Maximum size 10MB per document</p>
              </div>

              {/* File List */}
              {files.length > 0 && (
                <div className="space-y-3">
                  <h3 className="text-sm font-bold text-gray-900 uppercase tracking-wider">Selected Documents ({files.length})</h3>
                  {files.map((fileObj, index) => (
                    <div key={index} className="flex items-center gap-4 p-3 bg-white border border-gray-200 rounded-xl shadow-sm">
                      <div className="w-10 h-10 bg-gray-50 rounded-lg flex items-center justify-center shrink-0">
                        <FileText className="w-5 h-5 text-gray-400" />
                      </div>
                      <div className="flex-1 min-w-0">
                        <p className="text-sm font-medium text-gray-900 truncate">{fileObj.file.name}</p>
                        <p className="text-xs text-gray-500">{(fileObj.file.size / 1024 / 1024).toFixed(2)} MB</p>
                      </div>
                      <select 
                        value={fileObj.docKey} 
                        onChange={(e) => updateFileDocKey(index, e.target.value)}
                        className="text-sm border-gray-200 rounded-lg focus:ring-cyan-500 focus:border-cyan-500"
                      >
                        {DOC_TYPES.map(dt => (
                          <option key={dt.key} value={dt.key}>{dt.label}</option>
                        ))}
                      </select>
                      <button onClick={() => removeFile(index)} className="p-2 text-gray-400 hover:text-red-500 hover:bg-red-50 rounded-lg transition-colors">
                        <X className="w-4 h-4" />
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>
          ) : (
            <div className="py-12 flex flex-col items-center justify-center text-center">
              <div className="relative w-24 h-24 mb-6">
                <svg className="w-full h-full transform -rotate-90">
                  <circle cx="48" cy="48" r="45" fill="none" stroke="#f3f4f6" strokeWidth="6" />
                  <circle cx="48" cy="48" r="45" fill="none" stroke="#06b6d4" strokeWidth="6" strokeDasharray={`${progress * 2.83} 283`} className="transition-all duration-500 ease-out" />
                </svg>
                <div className="absolute inset-0 flex items-center justify-center">
                  <span className="text-xl font-bold text-gray-900">{progress}%</span>
                </div>
              </div>
              <h3 className="text-lg font-bold text-gray-900 mb-2">Processing Case Documents</h3>
              <p className="text-sm text-gray-500">Uploading files and running AI verification pipeline...</p>
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="p-6 border-t border-gray-100 bg-gray-50 flex justify-end gap-3">
          {!uploading && (
            <>
              <button onClick={onClose} className="px-5 py-2.5 text-sm font-semibold text-gray-700 bg-white border border-gray-300 rounded-full hover:bg-gray-50 transition-colors">
                Cancel
              </button>
              <button 
                onClick={handleSubmit} 
                disabled={files.length === 0 || !loanNumber.trim()}
                className="px-5 py-2.5 text-sm font-bold text-gray-900 bg-[#FEDF00] hover:bg-[#3CC4DA] rounded-full transition-colors disabled:opacity-50 disabled:cursor-not-allowed flex items-center gap-2"
              >
                Create Case
              </button>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
