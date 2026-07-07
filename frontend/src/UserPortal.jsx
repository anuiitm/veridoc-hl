import { useState, useEffect } from 'react';
import { Shield, LayoutDashboard, FileText, Settings, CreditCard, ChevronRight, CheckCircle2, AlertCircle, Plus, History, LogOut, Clock } from 'lucide-react';
import { Routes, Route, useNavigate, Link, useLocation } from 'react-router-dom';
import UserCaseView from './UserCaseView';
import CreateCaseModal from './CreateCaseModal';

const Sidebar = ({ user, onLogout }) => {
  const location = useLocation();
  const isActive = (path) => location.pathname === path || (path !== '/user' && location.pathname.startsWith(path));

  return (
    <aside className="w-64 bg-white border-r border-gray-100 flex flex-col h-screen sticky top-0">
      <div className="p-6">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 bg-cyan-100 rounded-xl flex items-center justify-center">
            <Shield className="w-6 h-6 text-cyan-600" />
          </div>
          <span className="text-xl font-bold text-gray-900 tracking-tight">VeriDoc <span className="text-cyan-500">AI</span></span>
        </div>
      </div>

      <nav className="flex-1 px-4 py-4 space-y-2">
        <Link to="/user" className={`flex items-center gap-3 px-4 py-3 rounded-xl font-medium transition-colors ${isActive('/user') ? 'bg-cyan-50 text-cyan-700' : 'text-gray-600 hover:bg-gray-50'}`}>
          <LayoutDashboard className="w-5 h-5" />
          Dashboard
        </Link>
        <Link to="/user/verify" className={`flex items-center gap-3 px-4 py-3 rounded-xl font-medium transition-colors ${isActive('/user/verify') ? 'bg-cyan-50 text-cyan-700' : 'text-gray-600 hover:bg-gray-50'}`}>
          <FileText className="w-5 h-5" />
          Verify docs
        </Link>
        <Link to="/user/past" className={`flex items-center gap-3 px-4 py-3 rounded-xl font-medium transition-colors ${isActive('/user/past') ? 'bg-cyan-50 text-cyan-700' : 'text-gray-600 hover:bg-gray-50'}`}>
          <History className="w-5 h-5" />
          Past cases
        </Link>
      </nav>

      <div className="p-4 border-t border-gray-100">
        <div className="flex items-center gap-3 px-4 py-3 mb-2">
          <div className="w-8 h-8 rounded-full bg-[#FEDF00] flex items-center justify-center text-gray-900 font-bold shadow-sm">
            {user?.username?.[0]?.toUpperCase() || 'U'}
          </div>
          <div className="flex-1 min-w-0">
            <p className="text-sm font-medium text-gray-900 truncate">{user?.username}</p>
            <p className="text-xs text-gray-500 truncate">User Portal</p>
          </div>
        </div>
        <button onClick={onLogout} className="w-full flex items-center gap-3 px-4 py-3 text-red-600 hover:bg-red-50 rounded-xl font-medium transition-colors">
          <LogOut className="w-5 h-5" />
          Log out
        </button>
      </div>
    </aside>
  );
};

const UserInsights = () => {
  const [stats, setStats] = useState({ total: 0, approved: 0, rejected: 0, pending: 0 });
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    fetch('/api/cases', {
      headers: { 'Authorization': `Bearer ${localStorage.getItem('hl_token')}` }
    })
    .then(r => r.json())
    .then(data => {
      if (data.cases) {
        const cases = data.cases;
        const total = cases.length;
        const approved = cases.filter(c => c.status === 'approved' || c.decision === 'approve' || c.decision === 'approved').length;
        const rejected = cases.filter(c => c.status === 'rejected' || c.decision === 'reject' || c.decision === 'rejected').length;
        const pending = total - approved - rejected;
        setStats({ total, approved, rejected, pending });
      }
      setLoading(false);
    })
    .catch(err => {
      console.error(err);
      setLoading(false);
    });
  }, []);

  return (
    <div className="p-8">
      <h2 className="text-2xl font-bold text-gray-900 mb-6">Dashboard Insights</h2>
      
      {loading ? (
        <div className="flex justify-center p-12"><div className="w-8 h-8 rounded-full border-4 border-cyan-200 border-t-cyan-600 animate-spin" /></div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-6 mb-8">
          {[
            { title: 'Total Cases', value: stats.total, icon: FileText, color: 'text-blue-600', bg: 'bg-blue-100' },
            { title: 'Approved', value: stats.approved, icon: CheckCircle2, color: 'text-emerald-600', bg: 'bg-emerald-100' },
            { title: 'Rejected', value: stats.rejected, icon: AlertCircle, color: 'text-red-600', bg: 'bg-red-100' },
            { title: 'Pending Review', value: stats.pending, icon: Clock, color: 'text-amber-600', bg: 'bg-amber-100' },
          ].map((stat, i) => (
            <div key={i} className="bg-white p-6 rounded-2xl border border-gray-200 shadow-sm flex flex-col">
              <div className="flex items-start justify-between mb-4">
                <div className={`w-12 h-12 rounded-xl flex items-center justify-center ${stat.bg}`}>
                  <stat.icon className={`w-6 h-6 ${stat.color}`} />
                </div>
              </div>
              <h3 className="text-gray-500 font-medium text-sm mb-1">{stat.title}</h3>
              <div className="text-3xl font-bold text-gray-900">{stat.value}</div>
            </div>
          ))}
        </div>
      )}
      
      <div className="bg-white rounded-2xl border border-gray-200 shadow-sm p-6 flex flex-col items-center justify-center min-h-[300px]">
         <div className="w-16 h-16 bg-cyan-100 rounded-full flex items-center justify-center mb-4">
           <LayoutDashboard className="w-8 h-8 text-cyan-600" />
         </div>
         <h3 className="text-xl font-bold text-gray-900 mb-2">Welcome to VeriDoc AI</h3>
         <p className="text-gray-500 text-center max-w-md">Navigate to "Verify docs" to create and manage your cases, or view your history in "Past cases".</p>
      </div>
    </div>
  );
};

const UserCasesView = () => {
  const [cases, setCases] = useState([]);
  const [loading, setLoading] = useState(true);
  const [isModalOpen, setIsModalOpen] = useState(false);
  const navigate = useNavigate();

  const fetchCases = () => {
    fetch('/api/cases', {
      headers: { 'Authorization': `Bearer ${localStorage.getItem('hl_token')}` }
    })
    .then(r => r.json())
    .then(data => {
      if (data.cases) setCases(data.cases);
      setLoading(false);
    })
    .catch(() => setLoading(false));
  };

  useEffect(() => {
    fetchCases();
  }, []);

  return (
    <div className="p-8">
      <div className="flex items-center justify-between mb-6">
        <h2 className="text-2xl font-bold text-gray-900">My Cases</h2>
        <button 
          onClick={() => setIsModalOpen(true)}
          className="flex items-center gap-2 px-5 py-2.5 bg-[#FEDF00] hover:bg-[#3CC4DA] text-gray-900 font-bold rounded-full transition-colors shadow-sm"
        >
          <Plus className="w-5 h-5" />
          Create Case
        </button>
      </div>

      <CreateCaseModal 
        isOpen={isModalOpen} 
        onClose={() => setIsModalOpen(false)} 
        onCaseCreated={(caseId) => {
          setIsModalOpen(false);
          fetchCases();
          // Optional: navigate(`/user/cases/${caseId}`);
        }} 
      />
      {loading ? (
        <div className="flex justify-center p-12"><div className="w-8 h-8 rounded-full border-4 border-cyan-200 border-t-cyan-600 animate-spin" /></div>
      ) : cases.length === 0 ? (
        <div className="bg-white rounded-2xl border border-gray-200 p-12 text-center shadow-sm">
          <FileText className="w-12 h-12 text-cyan-400 mx-auto mb-4" />
          <h3 className="text-xl font-bold text-gray-900">No Cases Found</h3>
          <p className="text-gray-500 mt-2">You don't have any cases assigned to you right now.</p>
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
          {cases.map((c) => (
            <div key={c.id} className="bg-white rounded-2xl border border-gray-200 p-6 shadow-sm hover:shadow-md transition-shadow cursor-pointer group" onClick={() => navigate(`/user/cases/${c.id}`)}>
              <div className="flex items-start justify-between mb-4">
                <div className="w-12 h-12 rounded-xl bg-cyan-50 flex items-center justify-center group-hover:scale-110 transition-transform">
                  <CreditCard className="w-6 h-6 text-cyan-600" />
                </div>
                <span className={`px-3 py-1 rounded-full text-xs font-semibold ${c.status === 'review' ? 'bg-amber-100 text-amber-700' : 'bg-emerald-100 text-emerald-700'}`}>
                  {c.status.toUpperCase()}
                </span>
              </div>
              <h3 className="text-lg font-bold text-gray-900 mb-1">{c.id}</h3>
              <p className="text-sm text-gray-500 mb-4">{c.loan_type_id?.toUpperCase() || 'Housing Loan'}</p>
              
              <div className="flex items-center justify-between text-sm pt-4 border-t border-gray-100">
                <span className="text-gray-500">Progress</span>
                <span className="font-semibold text-gray-900">{c.progress || '0%'}</span>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};

export default function UserPortal({ user, onLogout }) {
  return (
    <div className="min-h-screen bg-slate-50 flex font-sans">
      <Sidebar user={user} onLogout={onLogout} />
      <main className="flex-1 w-full max-w-[1400px] mx-auto p-8 overflow-y-auto">
        <Routes>
          <Route path="/" element={<UserInsights />} />
          <Route path="verify" element={<UserCasesView />} />
          <Route path="past" element={<div className="p-8 text-gray-500">Past cases (Under Construction)</div>} />
          <Route path="cases/:caseId" element={<UserCaseView user={user} />} />
        </Routes>
      </main>
    </div>
  );
}
