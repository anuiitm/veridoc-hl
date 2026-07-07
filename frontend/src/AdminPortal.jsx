import { useState, useEffect, useRef } from 'react';
import Login from './Login';
import {
  LayoutDashboard, ClipboardList, Users, ScrollText, Settings,
  ChevronRight, Plus, FileText, CreditCard, Car, GraduationCap, Briefcase, Heart,
  Edit3, Trash2, GripVertical, Upload, Sparkles, CheckCircle2, AlertCircle,
  X, ChevronDown, ToggleLeft, ToggleRight, ArrowUpCircle, ArrowDownCircle,
  Eye, History, FileSpreadsheet, Search, MoreHorizontal, Bell, CloudUpload,
  Shield, Zap, Brain, TestTube2, Save, Send,
  Clock, Calendar, PenTool, UserCheck, PlayCircle, Mail, CloudDownload, LogOut
} from 'lucide-react';

/* ─────────────────────────── MOCK DATA ─────────────────────────── */

const LOAN_TYPES = [];
const SECTIONS = [];
const DIFF_DATA = [
  { point: 'PAN Card', current: 'Required · Gov ID', extracted: 'Required · Gov ID', status: 'unchanged' },
  { point: 'Aadhaar Card', current: 'Required · Gov ID', extracted: 'Required · Biometric ID', status: 'modified' },
  { point: 'Passport', current: 'Optional · Gov ID', extracted: '—', status: 'removed' },
  { point: 'Salary Slips', current: 'Required · Income Doc', extracted: 'Required · Income Doc', status: 'unchanged' },
  { point: 'Form 16', current: 'Required · Tax Doc', extracted: 'Required · Tax Doc', status: 'unchanged' },
  { point: 'GST Certificate', current: '—', extracted: 'Required · Business Doc', status: 'added' },
  { point: 'Bank Statements', current: 'Required · 6 months', extracted: 'Required · 12 months', status: 'modified' },
  { point: 'CIBIL Report', current: '—', extracted: 'Required · Credit Report', status: 'added' },
];

const VERSION_HISTORY = [
  { version: 'v4', date: 'Jul 1, 2026 · 2:30 PM', author: 'Priya Sharma', changes: 3, status: 'Live' },
  { version: 'v3', date: 'Jun 28, 2026 · 11:15 AM', author: 'Anubhav Mishra', changes: 5, status: 'Archived' },
  { version: 'v2', date: 'Jun 20, 2026 · 4:45 PM', author: 'Ravi Kumar', changes: 8, status: 'Archived' },
  { version: 'v1', date: 'Jun 10, 2026 · 9:00 AM', author: 'Priya Sharma', changes: 18, status: 'Archived' },
];

const ROLES = [
  {
    key: 'maker',
    title: 'Checklist Maker',
    description: 'Creates and edits checklist points, sections, and AI evaluation criteria. Saves work as drafts.',
    icon: PenTool,
    color: 'cyan',
    permissions: ['Create & edit checklist points', 'Configure AI criteria', 'Save drafts', 'Request approval'],
    userCount: 4,
  },
  {
    key: 'approver',
    title: 'Approver',
    description: 'Reviews drafted checklists and approves them for publishing at a scheduled date and time.',
    icon: UserCheck,
    color: 'amber',
    permissions: ['Review draft checklists', 'Approve or reject changes', 'Schedule publish date & time', 'View audit trail'],
    userCount: 2,
  },
  {
    key: 'applier',
    title: 'Applier',
    description: 'Reviews approved checklists end-to-end and applies (deploys) them to the live application.',
    icon: PlayCircle,
    color: 'emerald',
    permissions: ['View approved checklists', 'Run final review', 'Apply changes to production', 'Trigger deployment'],
    userCount: 2,
  },
];

const USERS_DATA = [
  { id: 1, name: 'Priya Sharma', email: 'priya.sharma@veridoc.in', role: 'Approver', avatar: 'PS', avatarColor: 'bg-cyan-100', status: 'Active', lastActive: '2 min ago' },
  { id: 2, name: 'Anubhav Mishra', email: 'anubhav.m@veridoc.in', role: 'Checklist Maker', avatar: 'AM', avatarColor: 'bg-emerald-100', status: 'Active', lastActive: 'Just now' },
  { id: 3, name: 'Ravi Kumar', email: 'ravi.kumar@veridoc.in', role: 'Checklist Maker', avatar: 'RK', avatarColor: 'bg-blue-100', status: 'Active', lastActive: '1 hour ago' },
  { id: 4, name: 'Sneha Patel', email: 'sneha.p@veridoc.in', role: 'Applier', avatar: 'SP', avatarColor: 'bg-rose-100', status: 'Active', lastActive: '30 min ago' },
  { id: 5, name: 'Deepak Joshi', email: 'deepak.j@veridoc.in', role: 'Checklist Maker', avatar: 'DJ', avatarColor: 'bg-amber-100', status: 'Active', lastActive: '3 hours ago' },
  { id: 6, name: 'Meera Nair', email: 'meera.n@veridoc.in', role: 'Approver', avatar: 'MN', avatarColor: 'bg-fuchsia-100', status: 'Active', lastActive: '1 day ago' },
  { id: 7, name: 'Vikram Singh', email: 'vikram.s@veridoc.in', role: 'Applier', avatar: 'VS', avatarColor: 'bg-sky-100', status: 'Invited', lastActive: '—' },
  { id: 8, name: 'Kavita Rao', email: 'kavita.r@veridoc.in', role: 'Checklist Maker', avatar: 'KR', avatarColor: 'bg-lime-100', status: 'Active', lastActive: '5 hours ago' },
];

/* ─────────────────────────── ICON MAP ─────────────────────────── */

const LoanIcon = ({ type, className = '' }) => {
  const map = {
    home: FileText,
    credit: CreditCard,
    bike: Car,
    business: Briefcase,
    rural: GraduationCap,
    farmer: Heart,
    lap: Shield,
    gold: Zap,
  };
  const Icon = map[type] || FileText;
  return <Icon className={className} />;
};

/* ─────────────────────────── MAIN COMPONENT ─────────────────────────── */

export default function AdminPortal({ user, onLogout }) {
  const [loanTypes, setLoanTypes] = useState([]);
  const [sections, setSections] = useState(SECTIONS);
  const [versionHistory, setVersionHistory] = useState(VERSION_HISTORY);
  const [usersData, setUsersData] = useState(USERS_DATA);
  const [rolesData] = useState(ROLES);

  const [globalView, setGlobalView] = useState('Checklist');
  const [selectedLoan, setSelectedLoan] = useState(null);
  const [workspaceTab, setWorkspaceTab] = useState('Edit Checklist');
  const [modal, setModal] = useState({ isOpen: false, editingPointData: null });
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);

  /* ── API Fetching ── */
  useEffect(() => {
    if (!user) return;
    const token = localStorage.getItem('hl_token');
    const headers = { 'Authorization': `Bearer ${token}` };

    if (globalView === 'Checklist') {
      fetch('/api/admin/loan-types', { headers })
        .then(r => r.json())
        .then(data => {
          if (data.loan_types && data.loan_types.length > 0) {
            setLoanTypes(data.loan_types.map(lt => ({
              ...lt,
              points: lt.points_count || 0,
              lastUpdated: lt.last_updated ? new Date(lt.last_updated.replace(' ', 'T') + '+05:30').toLocaleString('en-IN', { timeZone: 'Asia/Kolkata', dateStyle: 'medium', timeStyle: 'short' }) : 'Unknown',
              statusColor: lt.status === 'active' ? 'emerald' : 'amber'
            })));
          }
        })
        .catch(console.error);
    } else if (globalView === 'Users & Roles') {
      fetch('/api/admin/users', { headers })
        .then(r => r.json())
        .then(data => {
          if (data.users) {
            setUsersData(data.users.map(u => ({
              id: u.username,
              name: u.username,
              email: u.username + '@veridoc.local',
              role: u.role,
              avatar: u.username.substring(0, 2).toUpperCase(),
              avatarColor: 'from-cyan-400 to-yellow-500',
              status: u.active ? 'Active' : 'Inactive',
              lastActive: u.created_at
            })));
          }
        })
        .catch(console.error);
    }
  }, [globalView, user]);

  useEffect(() => {
    if (selectedLoan && user) {
      const token = localStorage.getItem('hl_token');
      const headers = { 'Authorization': `Bearer ${token}` };
      
      fetch(`/api/admin/loan-types/${selectedLoan.id}/checklist`, { headers })
        .then(r => r.json())
        .then(data => {
          if (data.items && data.items.length > 0) {
            // Group by section
            const secs = {};
            data.items.forEach(it => {
              if (!secs[it.section]) secs[it.section] = [];
              secs[it.section].push({
                id: it.id,
                title: it.text,
                docType: it.mode,
                required: true,
                aiConfigured: it.mode === 'ai_check',
                section: it.section,
                criteria: it.criteria
              });
            });
            setSections(Object.keys(secs).map(k => ({ name: k, points: secs[k] })));
          }
        })
        .catch(console.error);
        
      fetch(`/api/admin/loan-types/${selectedLoan.id}/versions`, { headers })
        .then(r => r.json())
        .then(data => {
          if (data.versions) {
            setVersionHistory(data.versions.map((v, i) => ({
              version: `v${v.version}`,
              date: new Date(v.published_at.replace(' ', 'T') + '+05:30').toLocaleString('en-IN', { timeZone: 'Asia/Kolkata', dateStyle: 'medium', timeStyle: 'short' }),
              author: v.published_by,
              changes: 0,
              status: i === 0 ? 'Live' : 'Archived'
            })));
          }
        })
        .catch(console.error);
    }
  }, [selectedLoan, user]);

  /* ── Modal helpers ── */
  const openModal = (point = null) => setModal({ isOpen: true, editingPointData: point });
  const closeModal = () => setModal({ isOpen: false, editingPointData: null });

  /* ── Navigation helpers ── */
  const enterWorkspace = (loan) => {
    setSelectedLoan(loan);
    setWorkspaceTab('Checklist');
  };
  const exitWorkspace = () => {
    setSelectedLoan(null);
  };

  /* ─────────────────────────── SIDEBAR ─────────────────────────── */

  const Sidebar = () => (
    <aside className="w-64 bg-white border-r border-gray-100 flex flex-col h-screen sticky top-0 z-30">
      <div className="p-6">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 bg-cyan-100 rounded-xl flex items-center justify-center">
            <Shield className="w-6 h-6 text-cyan-600" />
          </div>
          <span className="text-xl font-bold text-gray-900 tracking-tight">VeriDoc <span className="text-cyan-500">AI</span></span>
        </div>
      </div>

      <nav className="flex-1 px-4 py-4 space-y-2">
        {(() => {
          let items = [];
          const r = user ? user.role : 'admin';
          if (r === 'super_admin' || r === 'admin') {
            items = [
              { id: 'Cases', icon: ClipboardList, label: 'Cases' },
              { id: 'Checklist', icon: ScrollText, label: 'Checklist' },
              { id: 'Users', icon: Users, label: 'Users' },
              { id: 'Audit Logs', icon: History, label: 'Audit Logs' },
            ];
          } else if (r === 'maker') {
            items = [
              { id: 'Checklist', icon: PenTool, label: 'Manage Checklists' },
              { id: 'Cases', icon: ClipboardList, label: 'Rejected Cases' },
            ];
          } else if (r === 'approver') {
            items = [
              { id: 'Checklist', icon: CheckCircle2, label: 'Pending Approvals' },
              { id: 'Audit Logs', icon: History, label: 'Audit Logs' },
            ];
          } else if (r === 'applier') {
            items = [
              { id: 'Checklist', icon: PlayCircle, label: 'Ready for Deployment' },
            ];
          }
          return items.map((item) => {
            const isActive = !selectedLoan && globalView === item.id;
            return (
              <button
                key={item.id}
                onClick={() => {
                  setGlobalView(item.id);
                  setSelectedLoan(null);
                }}
                className={`w-full flex items-center gap-3 px-4 py-3 rounded-xl font-medium transition-colors ${
                  isActive ? 'bg-cyan-50 text-cyan-700' : 'text-gray-600 hover:bg-gray-50'
                }`}
              >
                <item.icon className="w-5 h-5" />
                <span>{item.label}</span>
              </button>
            );
          });
        })()}
      </nav>

      {/* User Profile */}
      <div className="p-4 border-t border-gray-100">
        <div className="flex items-center gap-3 px-4 py-3 mb-2">
          <div className="w-8 h-8 rounded-full bg-[#FEDF00] flex items-center justify-center text-gray-900 font-bold">
            {user ? user.username.charAt(0).toUpperCase() : 'A'}
          </div>
          <div className="flex-1 min-w-0 text-left">
            <p className="text-sm font-medium text-gray-900 truncate">{user ? user.username : 'Admin'}</p>
            <p className="text-xs text-gray-500 truncate capitalize">{user ? user.role : 'Super Admin'}</p>
          </div>
        </div>
        <button onClick={onLogout} className="w-full flex items-center gap-3 px-4 py-3 text-red-600 hover:text-red-700 hover:bg-red-50 rounded-lg font-medium transition-colors">
          <LogOut className="w-5 h-5" />
          Log out
        </button>
      </div>
    </aside>
  );

  /* ─────────────────────────── SCREEN A: LOAN GRID ─────────────────────────── */

  const statusBadge = (status, color) => {
    const colors = {
      emerald: 'bg-emerald-50 text-emerald-700 ring-emerald-600/20',
      amber: 'bg-amber-50 text-amber-700 ring-amber-600/20',
      cyan: 'bg-cyan-50 text-cyan-700 ring-cyan-600/20',
    };
    return (
      <span className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-semibold ring-1 ring-inset ${colors[color]}`}>
        {color === 'emerald' && <CheckCircle2 className="w-3 h-3" />}
        {color === 'amber' && <AlertCircle className="w-3 h-3" />}
        {color === 'cyan' && <Eye className="w-3 h-3" />}
        {status}
      </span>
    );
  };

  const LoanGrid = () => (
    <div className="max-w-7xl mx-auto">
      <div className="flex items-center justify-between mb-10">
        <div>
          <h2 className="text-3xl font-extrabold text-slate-900 tracking-tight">Loan Portfolios</h2>
          <p className="text-slate-500 mt-2 font-medium">Manage verification pipelines and AI parameters across all active lending products</p>
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-6">
        {loanTypes.map((loan) => (
          <button
            key={loan.id}
            id={`loan-card-${loan.id}`}
            onClick={() => {
              if (loan.id === 'housing') {
                enterWorkspace(loan);
              } else {
                setGlobalView('Coming Soon');
              }
            }}
            className="group relative bg-white rounded-[2rem] border border-slate-200 p-8 text-left hover:border-cyan-300 hover:shadow-xl transition-all duration-300 cursor-pointer hover:-translate-y-1 overflow-hidden"
          >
            <div className="relative z-10 flex items-start justify-between mb-6">
              <div className="w-14 h-14 rounded-2xl bg-slate-100 border border-slate-200 flex items-center justify-center group-hover:bg-cyan-50 group-hover:border-cyan-200 transition-colors duration-300 shadow-sm">
                <LoanIcon type={loan.icon} className="w-7 h-7 text-slate-600 group-hover:text-cyan-600 transition-colors" />
              </div>
              {statusBadge(loan.status, loan.statusColor)}
            </div>
            
            <h3 className="relative z-10 text-lg font-bold text-slate-900 mb-2 group-hover:text-cyan-700 transition-colors">{loan.name}</h3>
            <p className="relative z-10 text-sm text-slate-500 mb-6 leading-relaxed line-clamp-2">{loan.description}</p>
            
            <div className="relative z-10 flex items-center gap-4 text-xs font-semibold text-slate-400">
              <span className="flex items-center gap-1.5 bg-slate-100 px-2.5 py-1.5 rounded-lg">
                <ClipboardList className="w-3.5 h-3.5 text-cyan-500" />
                {loan.points} Checks
              </span>
              <span className="flex items-center gap-1.5 bg-slate-100 px-2.5 py-1.5 rounded-lg">
                <Clock className="w-3.5 h-3.5 text-cyan-500" />
                {loan.lastUpdated}
              </span>
            </div>
          </button>
        ))}
      </div>
    </div>
  );

  /* ─────────────────────────── SCREEN B: WORKSPACE ─────────────────────────── */

  const handleSaveDraft = async () => {
    if (!selectedLoan) return;
    const items = sections.flatMap(s => s.points.map((p, i) => ({
      section: s.name,
      text: p.title,
      mode: p.docType,
      criteria: p.criteria || '',
      active: true,
      position: i
    })));
    try {
      await fetch(`/api/admin/loan-types/${selectedLoan.id}/checklist`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${localStorage.getItem('hl_token')}` },
        body: JSON.stringify({ items })
      });
      alert('Draft saved!');
    } catch (e) {
      alert('Failed to save draft');
    }
  };

  const handlePublish = async () => {
    if (!selectedLoan) return;
    try {
      await fetch(`/api/admin/loan-types/${selectedLoan.id}/publish`, {
        method: 'POST',
        headers: { 'Authorization': `Bearer ${localStorage.getItem('hl_token')}` }
      });
      alert('Published to app!');
    } catch (e) {
      alert('Failed to publish');
    }
  };

  const handleRequestApproval = async () => {
    if (!selectedLoan) return;
    try {
      await fetch(`/api/admin/loan-types/${selectedLoan.id}/checklist/request-approval`, {
        method: 'POST',
        headers: { 'Authorization': `Bearer ${localStorage.getItem('hl_token')}` }
      });
      alert('Approval requested!');
    } catch (e) {
      alert('Failed to request approval');
    }
  };

  const handleApprove = async () => {
    if (!selectedLoan) return;
    try {
      await fetch(`/api/admin/loan-types/${selectedLoan.id}/checklist/approve`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${localStorage.getItem('hl_token')}` },
        body: JSON.stringify({ scheduled_time: null })
      });
      alert('Checklist approved!');
    } catch (e) {
      alert('Failed to approve');
    }
  };

  const handleReject = async () => {
    if (!selectedLoan) return;
    try {
      await fetch(`/api/admin/loan-types/${selectedLoan.id}/checklist/reject`, {
        method: 'POST',
        headers: { 'Authorization': `Bearer ${localStorage.getItem('hl_token')}` }
      });
      alert('Checklist rejected!');
    } catch (e) {
      alert('Failed to reject');
    }
  };

  const WorkspaceHeader = () => (
    <div className="bg-white border-b border-gray-200">
      <div className="px-8 pt-6 pb-0">
        {/* Title row */}
        <div className="flex items-center justify-between mb-5">
          <div className="flex items-center gap-4">
            <div className="w-11 h-11 rounded-2xl bg-cyan-100 flex items-center justify-center">
              <LoanIcon type={selectedLoan.icon} className="w-5 h-5 text-cyan-700" />
            </div>
            <div>
              <h2 className="text-xl font-bold text-gray-900 tracking-tight">{selectedLoan.name}</h2>
              <div className="flex items-center gap-2 mt-0.5">
                {statusBadge(selectedLoan.status, selectedLoan.statusColor)}
                <span className="text-xs text-gray-400">· {selectedLoan.points} checklist points</span>
              </div>
            </div>
          </div>
          <div className="flex items-center gap-2.5">
            {(!user || user.role === 'maker' || user.role === 'admin' || user.role === 'super_admin') && (
              <button onClick={handleSaveDraft} className="inline-flex items-center gap-2 px-4 py-2.5 bg-white border border-gray-200 text-gray-700 text-sm font-medium rounded-xl hover:bg-gray-50 hover:border-gray-300 transition cursor-pointer shadow-sm">
                <Save className="w-4 h-4" />
                Save Draft
              </button>
            )}
            {user && user.role === 'maker' && (
              <button onClick={handleRequestApproval} className="inline-flex items-center gap-2 px-5 py-2.5 bg-cyan-600 text-white text-sm font-semibold rounded-xl hover:bg-cyan-700 shadow-lg shadow-cyan-500/25 transition-all duration-200 hover:shadow-xl cursor-pointer active:scale-[0.98]">
                <Send className="w-4 h-4" />
                Request Approval
              </button>
            )}
            {user && (user.role === 'approver' || user.role === 'admin' || user.role === 'super_admin') && (
              <>
                <button onClick={handleReject} className="inline-flex items-center gap-2 px-4 py-2.5 bg-white border border-rose-200 text-rose-700 text-sm font-medium rounded-xl hover:bg-rose-50 hover:border-rose-300 transition cursor-pointer shadow-sm">
                  <X className="w-4 h-4" />
                  Reject
                </button>
                <button onClick={handleApprove} className="inline-flex items-center gap-2 px-5 py-2.5 bg-emerald-600 text-white text-sm font-semibold rounded-xl hover:bg-emerald-700 shadow-lg shadow-emerald-500/25 transition-all duration-200 hover:shadow-xl cursor-pointer active:scale-[0.98]">
                  <CheckCircle2 className="w-4 h-4" />
                  Approve
                </button>
              </>
            )}
            {user && (user.role === 'applier' || user.role === 'admin' || user.role === 'super_admin') && (
              <button onClick={handlePublish} className="inline-flex items-center gap-2 px-5 py-2.5 bg-cyan-600 text-white text-sm font-semibold rounded-xl hover:bg-cyan-700 shadow-lg shadow-cyan-500/25 transition-all duration-200 hover:shadow-xl cursor-pointer active:scale-[0.98]">
                <Send className="w-4 h-4" />
                Deploy to Production
              </button>
            )}
          </div>
        </div>

        {/* Tabs */}
        <div className="flex items-center gap-1">
          {[
            { key: 'Edit Checklist', icon: ClipboardList },
            { key: 'Current Checklist', icon: Eye },
            { key: 'Change History', icon: History },
            { key: 'Import Excel', icon: FileSpreadsheet },
          ].map(({ key, icon: Icon }) => (
            <button
              key={key}
              id={`tab-${key.replace(' ', '-').toLowerCase()}`}
              onClick={() => setWorkspaceTab(key)}
              className={`flex items-center gap-2 px-4 py-3 text-sm font-medium border-b-2 transition-all duration-150 cursor-pointer -mb-px ${
                workspaceTab === key
                  ? 'border-cyan-600 text-cyan-700'
                  : 'border-transparent text-gray-500 hover:text-gray-700 hover:border-gray-300'
              }`}
            >
              <Icon className="w-4 h-4" />
              {key}
            </button>
          ))}
        </div>
      </div>
    </div>
  );

  /* ── Checklist Tab ── */

  const ChecklistTab = () => (
    <div className="p-8">
      <div className="flex items-center justify-between mb-6">
        <div>
          <h3 className="text-lg font-semibold text-gray-900">Checklist Points</h3>
          <p className="text-sm text-gray-500 mt-0.5">Configure document requirements and AI evaluation criteria</p>
        </div>
        <button
          id="add-point-btn"
          onClick={() => openModal(null)}
          className="inline-flex items-center gap-2 px-4 py-2.5 bg-cyan-600 text-white text-sm font-semibold rounded-xl shadow-lg shadow-cyan-500/25 hover:bg-cyan-700 transition-all cursor-pointer active:scale-[0.98]"
        >
          <Plus className="w-4 h-4" />
          Add Point
        </button>
      </div>

      <div className="space-y-6">
        {sections.map((section) => (
          <div key={section.name} className="bg-white rounded-2xl border border-gray-200 overflow-hidden shadow-sm">
            {/* Section header */}
            <div className="px-6 py-4 bg-gray-50 border-b border-gray-100 flex items-center justify-between">
              <div className="flex items-center gap-3">
                <div className="w-2 h-2 rounded-full bg-cyan-500" />
                <h4 className="text-sm font-semibold text-gray-800">{section.name}</h4>
                <span className="text-xs text-gray-400 font-medium">{section.points.length} items</span>
              </div>
              <button className="text-xs text-gray-400 hover:text-cyan-600 font-medium transition cursor-pointer">
                Collapse
              </button>
            </div>

            {/* Rows */}
            <div className="divide-y divide-gray-100">
              {section.points.map((point) => (
                <div
                  key={point.id}
                  className="flex items-center gap-4 px-6 py-4 hover:bg-cyan-50/40 transition-colors duration-150 group"
                >
                  <GripVertical className="w-4 h-4 text-gray-300 group-hover:text-gray-400 cursor-grab flex-shrink-0" />

                  <div className="flex-1 min-w-0">
                    <div className="flex items-center gap-3">
                      <p className="text-sm font-medium text-gray-900">{point.title}</p>
                      {point.aiConfigured && (
                        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-cyan-50 text-cyan-600 text-[11px] font-semibold ring-1 ring-inset ring-cyan-500/20">
                          <Brain className="w-3 h-3 animate-soft-pulse" />
                          AI
                        </span>
                      )}
                    </div>
                    <p className="text-xs text-gray-400 mt-0.5">{point.docType}</p>
                  </div>

                  <div className="flex items-center gap-3 flex-shrink-0">
                    {point.required ? (
                      <span className="inline-flex items-center px-2.5 py-1 rounded-full text-[11px] font-semibold bg-rose-50 text-rose-600 ring-1 ring-inset ring-rose-500/20">
                        Required
                      </span>
                    ) : (
                      <span className="inline-flex items-center px-2.5 py-1 rounded-full text-[11px] font-semibold bg-gray-50 text-gray-500 ring-1 ring-inset ring-gray-500/10">
                        Optional
                      </span>
                    )}
                    <button
                      onClick={() => openModal(point)}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-gray-500 bg-white border border-gray-200 rounded-lg hover:text-cyan-600 hover:border-cyan-300 hover:bg-cyan-50 transition-all opacity-0 group-hover:opacity-100 cursor-pointer"
                    >
                      <Edit3 className="w-3 h-3" />
                      Edit
                    </button>
                    <button className="p-1.5 text-gray-400 hover:text-red-500 transition opacity-0 group-hover:opacity-100 cursor-pointer">
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </div>
        ))}
      </div>
    </div>
  );

  /* ── Versions Tab ── */

  const VersionsTab = () => (
    <div className="p-8">
      <div className="mb-6">
        <h3 className="text-lg font-semibold text-gray-900">Version History</h3>
        <p className="text-sm text-gray-500 mt-0.5">Track changes and rollback to previous versions</p>
      </div>
      <div className="bg-white rounded-2xl border border-gray-200 overflow-hidden shadow-sm">
        <div className="divide-y divide-gray-100">
          {versionHistory.map((v, i) => (
            <div
              key={v.version}
              className="flex items-center gap-5 px-6 py-5 hover:bg-gray-50 transition-colors"
            >
              <div className={`w-10 h-10 rounded-xl flex items-center justify-center text-sm font-bold ${
                i === 0
                  ? 'bg-cyan-100 text-cyan-700'
                  : 'bg-gray-100 text-gray-500'
              }`}>
                {v.version}
              </div>
              <div className="flex-1 min-w-0">
                <div className="flex items-center gap-3">
                  <p className="text-sm font-semibold text-gray-900">{v.date}</p>
                  {v.status === 'Live' && (
                    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold bg-emerald-50 text-emerald-600 ring-1 ring-inset ring-emerald-500/20">
                      <Zap className="w-3 h-3" />
                      Live
                    </span>
                  )}
                </div>
                <p className="text-xs text-gray-400 mt-0.5">
                  by {v.author} · {v.changes} changes
                </p>
              </div>
              <div className="flex items-center gap-2">
                <button
                  onClick={async () => {
                    const res = await fetch(`/api/admin/loan-types/${selectedLoan.id}/versions/${v.version.replace('v', '')}/csv`, {
                      headers: { 'Authorization': `Bearer ${localStorage.getItem('hl_token')}` }
                    });
                    if (res.ok) {
                      const blob = await res.blob();
                      const url = window.URL.createObjectURL(blob);
                      const a = document.createElement('a');
                      a.href = url;
                      a.download = `checklist_${selectedLoan.id}_${v.version}.csv`;
                      a.click();
                      window.URL.revokeObjectURL(url);
                    } else {
                      alert('Failed to download CSV');
                    }
                  }}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-gray-500 bg-white border border-gray-200 rounded-lg hover:text-cyan-600 hover:border-cyan-300 transition cursor-pointer"
                >
                  <CloudDownload className="w-3 h-3" />
                  CSV
                </button>
                <button className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-gray-500 bg-white border border-gray-200 rounded-lg hover:text-cyan-600 hover:border-cyan-300 transition cursor-pointer">
                  <Eye className="w-3 h-3" />
                  View
                </button>
                {i !== 0 && (
                  <button className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-gray-500 bg-white border border-gray-200 rounded-lg hover:text-amber-600 hover:border-amber-300 transition cursor-pointer">
                    <History className="w-3 h-3" />
                    Restore
                  </button>
                )}
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );

  /* ── Preview Tab ── */

  const PreviewTab = () => {
    const totalPoints = sections.reduce((sum, s) => sum + s.points.length, 0);
    const requiredCount = sections.reduce((sum, s) => sum + s.points.filter(p => p.required).length, 0);
    const optionalCount = totalPoints - requiredCount;

    return (
      <div className="p-8">
        <div className="flex items-center justify-between mb-6">
          <div>
            <h3 className="text-lg font-semibold text-gray-900">Checklist Preview</h3>
            <p className="text-sm text-gray-500 mt-0.5">This is how the checklist will appear to the end-user when published</p>
          </div>
          <div className="flex items-center gap-5 text-xs font-medium text-gray-500">
            <span className="flex items-center gap-1.5">
              <ClipboardList className="w-3.5 h-3.5 text-cyan-500" />
              {totalPoints} total points
            </span>
            <span className="flex items-center gap-1.5">
              <span className="w-2 h-2 rounded-full bg-rose-400" />
              {requiredCount} required
            </span>
            <span className="flex items-center gap-1.5">
              <span className="w-2 h-2 rounded-full bg-gray-300" />
              {optionalCount} optional
            </span>
          </div>
        </div>

        {/* User-facing banner */}
        <div className="bg-slate-900 rounded-2xl p-6 mb-6 text-white">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-xs font-medium text-slate-400 mb-1">Required Documents For</p>
              <h3 className="text-xl font-bold">{selectedLoan.name}</h3>
              <p className="text-sm text-slate-400 mt-1">Please upload all required documents to proceed with your application</p>
            </div>
            <div className="text-right">
              <div className="text-3xl font-bold">{totalPoints}</div>
              <p className="text-xs text-slate-400 font-medium">Documents</p>
            </div>
          </div>
          <div className="flex items-center gap-2 mt-4">
            <div className="h-2 flex-1 bg-white/10 rounded-full overflow-hidden">
              <div className="h-full w-0 bg-cyan-500 rounded-full" />
            </div>
            <span className="text-xs font-medium text-slate-400">0 / {totalPoints} uploaded</span>
          </div>
        </div>

        {/* Full checklist */}
        <div className="space-y-5">
          {sections.map((section, sIdx) => (
            <div key={section.name} className="bg-white rounded-2xl border border-gray-200 overflow-hidden shadow-sm">
              <div className="px-6 py-4 bg-gray-50 border-b border-gray-100 flex items-center justify-between">
                <div className="flex items-center gap-3">
                  <div className="w-7 h-7 rounded-lg bg-slate-200 flex items-center justify-center text-sm font-bold text-slate-600">
                    {sIdx + 1}
                  </div>
                  <h4 className="text-sm font-semibold text-gray-800">{section.name}</h4>
                  <span className="text-xs text-gray-400 font-medium">{section.points.length} documents</span>
                </div>
              </div>

              <div className="divide-y divide-gray-100">
                {section.points.map((point) => (
                  <div
                    key={point.id}
                    className="flex items-center gap-4 px-6 py-4 hover:bg-gray-50/50 transition-colors"
                  >
                    {/* Upload circle */}
                    <div className="w-10 h-10 rounded-xl border-2 border-dashed border-gray-200 flex items-center justify-center flex-shrink-0">
                      <Upload className="w-4 h-4 text-gray-300" />
                    </div>

                    <div className="flex-1 min-w-0">
                      <div className="flex items-center gap-2.5">
                        <p className="text-sm font-medium text-gray-900">{point.title}</p>
                        {point.aiConfigured && (
                          <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-md bg-cyan-50 text-cyan-500 text-[10px] font-semibold ring-1 ring-inset ring-cyan-500/20">
                            <Brain className="w-2.5 h-2.5" />
                            AI verified
                          </span>
                        )}
                      </div>
                      <p className="text-xs text-gray-400 mt-0.5">{point.docType}</p>
                    </div>

                    <div className="flex items-center gap-3 flex-shrink-0">
                      {point.required ? (
                        <span className="inline-flex items-center px-2.5 py-1 rounded-full text-[11px] font-semibold bg-rose-50 text-rose-600 ring-1 ring-inset ring-rose-500/20">
                          Required
                        </span>
                      ) : (
                        <span className="inline-flex items-center px-2.5 py-1 rounded-full text-[11px] font-semibold bg-gray-50 text-gray-500 ring-1 ring-inset ring-gray-500/10">
                          Optional
                        </span>
                      )}
                      <button className="inline-flex items-center gap-1.5 px-3.5 py-2 text-xs font-medium text-cyan-600 bg-cyan-50 rounded-lg hover:bg-cyan-100 transition cursor-pointer ring-1 ring-inset ring-cyan-500/20">
                        <Upload className="w-3 h-3" />
                        Upload
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>
      </div>
    );
  };

  /* ── Import Tab ── */

  const ImportTab = () => {
    const [diffData, setDiffData] = useState(null);
    const [rawExtracted, setRawExtracted] = useState(null);
    const [isUploading, setIsUploading] = useState(false);
    const fileInputRef = useRef(null);

    const handleFileUpload = async (e) => {
      const file = e.target.files[0];
      if (!file) return;

      setIsUploading(true);
      const formData = new FormData();
      formData.append('file', file);

      try {
        const res = await fetch(`/api/admin/loan-types/${selectedLoan.id}/upload-excel`, {
          method: 'POST',
          headers: {
            'Authorization': `Bearer ${localStorage.getItem('hl_token')}`
          },
          body: formData
        });
        const data = await res.json();
        if (data.ok) {
          setDiffData(data.diff);
          setRawExtracted(data.raw_extracted);
        } else {
          alert('Failed to process file: ' + data.detail);
        }
      } catch (err) {
        alert('Upload failed: ' + err.message);
      } finally {
        setIsUploading(false);
      }
    };

    const handleMerge = async () => {
      if (!rawExtracted) return;
      try {
        await fetch(`/api/admin/loan-types/${selectedLoan.id}/checklist`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${localStorage.getItem('hl_token')}` },
          body: JSON.stringify({ items: rawExtracted })
        });
        alert('Points merged to draft successfully!');
        setDiffData(null);
        setRawExtracted(null);
        setWorkspaceTab('Edit Checklist');
        // A full implementation would trigger a refetch of the checklist here
      } catch (e) {
        alert('Failed to merge points: ' + e.message);
      }
    };

    return (
      <div className="p-8">
        <div className="mb-6">
          <div className="flex items-center gap-3 mb-1">
            <h3 className="text-lg font-semibold text-gray-900">Smart AI Excel Import</h3>
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-semibold bg-cyan-50 text-cyan-600 ring-1 ring-inset ring-cyan-500/20">
              <Sparkles className="w-3 h-3" />
              AI-Powered
            </span>
          </div>
          <p className="text-sm text-gray-500">Upload an Excel checklist file and let AI extract, compare, and merge changes automatically</p>
        </div>

        {/* Dropzone */}
        {!diffData && (
          <div
            onClick={() => fileInputRef.current?.click()}
            className="bg-white rounded-2xl border-2 border-dashed border-gray-200 p-10 flex flex-col items-center justify-center gap-4 hover:border-cyan-300 hover:bg-cyan-50/20 transition-all duration-300 cursor-pointer mb-8 group"
          >
            <input type="file" ref={fileInputRef} className="hidden" accept=".xlsx,.xls,.csv" onChange={handleFileUpload} />
            <div className="w-16 h-16 rounded-2xl bg-gray-100 group-hover:bg-cyan-100 flex items-center justify-center transition-colors duration-300">
              {isUploading ? (
                <div className="w-8 h-8 rounded-full border-4 border-cyan-200 border-t-cyan-600 animate-spin" />
              ) : (
                <CloudUpload className="w-8 h-8 text-gray-400 group-hover:text-cyan-600 transition-colors duration-300" />
              )}
            </div>
            <div className="text-center">
              <p className="text-sm font-semibold text-gray-700">
                {isUploading ? 'Extracting points with AI...' : 'Drop your Excel file here, or browse'}
              </p>
              {!isUploading && <p className="text-xs text-gray-400 mt-1">Supports .xlsx, .xls, .csv — Max 10MB</p>}
            </div>
          </div>
        )}

        {/* AI Diff Panel */}
        {diffData && (
          <div>
            <div className="flex items-center justify-between mb-4">
              <div className="flex items-center gap-3">
                <h4 className="text-base font-semibold text-gray-900">Review & Diff</h4>
                <span className="text-xs text-gray-400">AI has extracted {diffData.length} points</span>
              </div>
              <div className="flex items-center gap-4 text-xs font-medium">
                <span className="flex items-center gap-1.5 text-emerald-600"><ArrowUpCircle className="w-3.5 h-3.5" />{diffData.filter(d => d.status === 'added').length} Added</span>
                <span className="flex items-center gap-1.5 text-red-500"><ArrowDownCircle className="w-3.5 h-3.5" />{diffData.filter(d => d.status === 'removed').length} Removed</span>
                <span className="flex items-center gap-1.5 text-amber-600"><AlertCircle className="w-3.5 h-3.5" />{diffData.filter(d => d.status === 'modified').length} Modified</span>
              </div>
            </div>

            <div className="bg-white rounded-2xl border border-gray-200 overflow-hidden shadow-sm">
              <table className="w-full">
                <thead>
                  <tr className="bg-gray-50 border-b border-gray-200">
                    <th className="text-left text-xs font-semibold text-gray-500 uppercase tracking-wider px-6 py-3 w-1/4">Point</th>
                    <th className="text-left text-xs font-semibold text-gray-500 uppercase tracking-wider px-6 py-3">Current Live</th>
                    <th className="text-left text-xs font-semibold text-gray-500 uppercase tracking-wider px-6 py-3">AI Extracted</th>
                    <th className="text-left text-xs font-semibold text-gray-500 uppercase tracking-wider px-6 py-3 w-20">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-100">
                  {diffData.map((row, i) => {
                    const bg = {
                      added: 'bg-emerald-50/60',
                      removed: 'bg-red-50/60',
                      modified: 'bg-amber-50/60',
                      unchanged: '',
                    }[row.status] || '';
                    const badge = {
                      added: 'bg-emerald-100 text-emerald-700',
                      removed: 'bg-red-100 text-red-700',
                      modified: 'bg-amber-100 text-amber-700',
                      unchanged: 'bg-gray-100 text-gray-500',
                    }[row.status] || 'bg-gray-100 text-gray-500';
                    return (
                      <tr key={i} className={`${bg} transition-colors`}>
                        <td className="px-6 py-3.5 text-sm font-medium text-gray-900">{row.point}</td>
                        <td className="px-6 py-3.5 text-sm text-gray-600">{row.current}</td>
                        <td className="px-6 py-3.5 text-sm text-gray-600">{row.extracted}</td>
                        <td className="px-6 py-3.5">
                          <span className={`inline-flex px-2 py-0.5 rounded-md text-[11px] font-semibold capitalize ${badge}`}>
                            {row.status}
                          </span>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>

            <div className="flex items-center justify-end gap-3 mt-5">
              <button onClick={() => setDiffData(null)} className="inline-flex items-center gap-2 px-4 py-2.5 bg-white border border-gray-200 text-gray-700 text-sm font-medium rounded-xl hover:bg-gray-50 hover:border-gray-300 transition cursor-pointer shadow-sm">
                Discard
              </button>
              <button onClick={handleMerge} className="inline-flex items-center gap-2 px-5 py-2.5 bg-emerald-600 text-white text-sm font-semibold rounded-xl shadow-lg shadow-emerald-500/25 hover:bg-emerald-700 transition-all cursor-pointer active:scale-[0.98]">
                <CheckCircle2 className="w-4 h-4" />
                Merge Changes to Draft
              </button>
            </div>
          </div>
        )}
      </div>
    );
  };

  const Workspace = () => (
    <div>
      <WorkspaceHeader />
      {workspaceTab === 'Edit Checklist' && <ChecklistTab />}
      {workspaceTab === 'Change History' && <VersionsTab />}
      {workspaceTab === 'Current Checklist' && <PreviewTab />}
      {workspaceTab === 'Import Excel' && <ImportTab />}
    </div>
  );

  /* ─────────────────────────── MODAL ─────────────────────────── */

  const [manualOverride, setManualOverride] = useState(false);
  const [isRequired, setIsRequired] = useState(true);

  const EditModal = () => {
    if (!modal.isOpen) return null;
    const isEditing = !!modal.editingPointData;
    const point = modal.editingPointData || {};

    return (
      <div className="fixed inset-0 z-50 flex items-center justify-center p-4 animate-fadeIn" onClick={closeModal}>
        {/* Backdrop */}
        <div className="absolute inset-0 bg-black/40 backdrop-blur-sm" />

        {/* Modal */}
        <div
          className="relative bg-white rounded-2xl shadow-2xl w-full max-w-2xl max-h-[90vh] overflow-y-auto animate-slideUp"
          onClick={(e) => e.stopPropagation()}
        >
          {/* Header */}
          <div className="flex items-center justify-between px-7 py-5 border-b border-gray-100">
            <div>
              <h3 className="text-lg font-bold text-gray-900">
                {isEditing ? 'Edit Checklist Point' : 'Add New Checklist Point'}
              </h3>
              <p className="text-sm text-gray-500 mt-0.5">
                {isEditing ? `Editing "${point.title}"` : 'Define a new document requirement'}
              </p>
            </div>
            <button
              onClick={closeModal}
              className="p-2 rounded-lg hover:bg-gray-100 transition cursor-pointer"
            >
              <X className="w-5 h-5 text-gray-400" />
            </button>
          </div>

          {/* Body */}
          <div className="px-7 py-6 space-y-8">
            {/* Section 1: Human-Facing */}
            <div>
              <div className="flex items-center gap-2 mb-4">
                <div className="w-6 h-6 rounded-lg bg-cyan-100 flex items-center justify-center">
                  <FileText className="w-3.5 h-3.5 text-cyan-600" />
                </div>
                <h4 className="text-sm font-semibold text-gray-800">Human-Facing Configuration</h4>
              </div>

              <div className="grid grid-cols-2 gap-4">
                <div>
                  <label className="block text-xs font-semibold text-gray-600 mb-1.5">Display Title</label>
                  <input
                    type="text"
                    defaultValue={point.title || ''}
                    placeholder="e.g. PAN Card"
                    className="w-full px-4 py-2.5 bg-gray-50 border border-gray-200 rounded-xl text-sm focus:outline-none focus:ring-2 focus:ring-cyan-500/20 focus:border-cyan-400 transition placeholder:text-gray-400"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-gray-600 mb-1.5">Section</label>
                  <div className="relative">
                    <select
                      defaultValue={point.section || ''}
                      className="w-full appearance-none px-4 py-2.5 bg-gray-50 border border-gray-200 rounded-xl text-sm focus:outline-none focus:ring-2 focus:ring-cyan-500/20 focus:border-cyan-400 transition cursor-pointer"
                    >
                      <option value="">Select section…</option>
                      <option>Identity Documents</option>
                      <option>Income Proof</option>
                      <option>Property Documents</option>
                      <option>Employment Verification</option>
                    </select>
                    <ChevronDown className="absolute right-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400 pointer-events-none" />
                  </div>
                </div>
              </div>
            </div>

            {/* Divider */}
            <div className="border-t border-gray-100" />

            {/* Section 2: Machine-Facing */}
            <div>
              <div className="flex items-center gap-2 mb-4">
                <div className="w-6 h-6 rounded-lg bg-yellow-100 flex items-center justify-center">
                  <Brain className="w-3.5 h-3.5 text-yellow-600" />
                </div>
                <h4 className="text-sm font-semibold text-gray-800">Machine-Facing — AI Configuration</h4>
              </div>

              <div className="space-y-4">
                <div>
                  <label className="block text-xs font-semibold text-gray-600 mb-1.5">Expected Document Class</label>
                  <div className="relative">
                    <select className="w-full appearance-none px-4 py-2.5 bg-gray-50 border border-gray-200 rounded-xl text-sm focus:outline-none focus:ring-2 focus:ring-cyan-500/20 focus:border-cyan-400 transition cursor-pointer">
                      <option>Government ID</option>
                      <option>Income Document</option>
                      <option>Tax Document</option>
                      <option>Financial Statement</option>
                      <option>Legal Document</option>
                      <option>Employment Document</option>
                    </select>
                    <ChevronDown className="absolute right-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400 pointer-events-none" />
                  </div>
                </div>

                <div>
                  <div className="flex items-center justify-between mb-1.5">
                    <label className="text-xs font-semibold text-gray-600">AI Evaluation Criteria</label>
                    <button className="inline-flex items-center gap-1.5 px-2.5 py-1 text-[11px] font-semibold text-cyan-600 bg-cyan-50 rounded-lg hover:bg-cyan-100 transition cursor-pointer ring-1 ring-inset ring-cyan-500/20">
                      <Sparkles className="w-3 h-3" />
                      Auto-Draft AI Prompt
                    </button>
                  </div>
                  <textarea
                    rows={4}
                    defaultValue={isEditing && point.aiConfigured ? 'Verify the document is a valid PAN card issued by the Income Tax Department of India. Check that the PAN number follows the format: AAAAA9999A. Ensure the name on the PAN card matches the applicant\'s name.' : ''}
                    placeholder="Describe what the AI should verify when evaluating this document…"
                    className="w-full px-4 py-3 bg-gray-50 border border-gray-200 rounded-xl text-sm focus:outline-none focus:ring-2 focus:ring-cyan-500/20 focus:border-cyan-400 transition placeholder:text-gray-400 resize-none leading-relaxed"
                  />
                </div>

                {/* Sandbox Upload */}
                <div>
                  <label className="block text-xs font-semibold text-gray-600 mb-1.5">Sandbox — Test AI Prompt</label>
                  <div className="border-2 border-dashed border-gray-200 rounded-xl p-5 flex items-center gap-4 hover:border-cyan-300 hover:bg-cyan-50/20 transition-all cursor-pointer group">
                    <div className="w-10 h-10 rounded-xl bg-gray-100 group-hover:bg-cyan-100 flex items-center justify-center transition-colors">
                      <TestTube2 className="w-5 h-5 text-gray-400 group-hover:text-cyan-600 transition-colors" />
                    </div>
                    <div>
                      <p className="text-sm font-medium text-gray-700">Upload a sample document to test</p>
                      <p className="text-[11px] text-gray-400 mt-0.5">Drop a file here to see how the AI evaluates it against your criteria</p>
                    </div>
                  </div>
                </div>
              </div>
            </div>

            {/* Divider */}
            <div className="border-t border-gray-100" />

            {/* Section 3: Rules */}
            <div>
              <div className="flex items-center gap-2 mb-4">
                <div className="w-6 h-6 rounded-lg bg-emerald-100 flex items-center justify-center">
                  <Shield className="w-3.5 h-3.5 text-emerald-600" />
                </div>
                <h4 className="text-sm font-semibold text-gray-800">Rules & Overrides</h4>
              </div>

              <div className="space-y-5">
                {/* Required/Optional Radio */}
                <div>
                  <label className="block text-xs font-semibold text-gray-600 mb-2">Document Requirement</label>
                  <div className="flex items-center gap-4">
                    <label className="flex items-center gap-2 cursor-pointer">
                      <input
                        type="radio"
                        name="requirement"
                        value="required"
                        checked={isRequired}
                        onChange={() => setIsRequired(true)}
                        className="w-4 h-4 text-cyan-600 border-gray-300 focus:ring-cyan-500 accent-cyan-600"
                      />
                      <span className="text-sm font-medium text-gray-700">Required</span>
                    </label>
                    <label className="flex items-center gap-2 cursor-pointer">
                      <input
                        type="radio"
                        name="requirement"
                        value="optional"
                        checked={!isRequired}
                        onChange={() => setIsRequired(false)}
                        className="w-4 h-4 text-cyan-600 border-gray-300 focus:ring-cyan-500 accent-cyan-600"
                      />
                      <span className="text-sm font-medium text-gray-700">Optional</span>
                    </label>
                  </div>
                </div>

                {/* Manual Override Toggle */}
                <div className="flex items-center justify-between p-4 bg-gray-50 rounded-xl">
                  <div>
                    <p className="text-sm font-medium text-gray-700">Allow Manual Team Override</p>
                    <p className="text-[11px] text-gray-400 mt-0.5">Let field agents bypass the AI decision when needed</p>
                  </div>
                  <button
                    onClick={() => setManualOverride(!manualOverride)}
                    className="cursor-pointer transition-colors"
                  >
                    {manualOverride ? (
                      <ToggleRight className="w-10 h-10 text-cyan-600" />
                    ) : (
                      <ToggleLeft className="w-10 h-10 text-gray-300" />
                    )}
                  </button>
                </div>
              </div>
            </div>
          </div>

          {/* Footer */}
          <div className="flex items-center justify-end gap-3 px-7 py-5 border-t border-gray-100 bg-gray-50/50 rounded-b-2xl">
            <button
              onClick={closeModal}
              className="px-5 py-2.5 text-sm font-medium text-gray-700 bg-white border border-gray-200 rounded-xl hover:bg-gray-50 hover:border-gray-300 transition cursor-pointer shadow-sm"
            >
              Cancel
            </button>
            <button className="inline-flex items-center gap-2 px-5 py-2.5 bg-cyan-600 text-white text-sm font-semibold rounded-xl hover:bg-cyan-700 transition-all cursor-pointer active:scale-[0.98]">
              <Save className="w-4 h-4" />
              Save to Draft
            </button>
          </div>
        </div>
      </div>
    );
  };

  /* ─────────────────────────── USERS & ROLES VIEW ─────────────────────────── */

  const UsersAndRolesView = () => {
    const [usersList, setUsersList] = useState([]);
    const [loadingUsers, setLoadingUsers] = useState(true);
    const [isModalOpen, setIsModalOpen] = useState(false);
    const [newUser, setNewUser] = useState({ username: '', password: '', role: 'verifier' });
    const [errorMsg, setErrorMsg] = useState('');

    const fetchUsers = () => {
      setLoadingUsers(true);
      fetch('/api/admin/users', {
        headers: { 'Authorization': `Bearer ${localStorage.getItem('hl_token')}` }
      })
      .then(r => r.json())
      .then(data => {
        if (data.users) {
          // map backend users to frontend schema
          const mapped = data.users.map((u, i) => ({
            id: u.username,
            name: u.username,
            email: `${u.username}@veridoc.in`,
            role: u.role === 'super_admin' ? 'Super Admin' : (u.role === 'admin' ? 'Admin' : (u.role === 'maker' ? 'Maker' : (u.role === 'approver' ? 'Approver' : (u.role === 'applier' ? 'Applier' : 'Verifier')))),
            avatar: u.username.substring(0, 2).toUpperCase(),
            avatarColor: 'bg-cyan-100',
            status: u.active ? 'Active' : 'Inactive',
            lastActive: 'Just now'
          }));
          setUsersList(mapped);
        }
        setLoadingUsers(false);
      })
      .catch(err => {
        console.error(err);
        setLoadingUsers(false);
      });
    };

    useEffect(() => {
      fetchUsers();
    }, []);

    const handleCreateUser = async (e) => {
      e.preventDefault();
      setErrorMsg('');
      try {
        const res = await fetch('/api/admin/users', {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'Authorization': `Bearer ${localStorage.getItem('hl_token')}`
          },
          body: JSON.stringify({
            username: newUser.username,
            password: newUser.password,
            role: newUser.role
          })
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || 'Failed to create user');
        setIsModalOpen(false);
        setNewUser({ username: '', password: '', role: 'checker' });
        fetchUsers();
      } catch (err) {
        setErrorMsg(err.message);
      }
    };
    const roleColors = {
      cyan: { bg: 'from-cyan-50 to-yellow-50', border: 'border-cyan-100', icon: 'text-cyan-600', iconBg: 'bg-cyan-100', badge: 'bg-cyan-50 text-cyan-700 ring-cyan-600/20', hoverBorder: 'hover:border-cyan-300' },
      amber: { bg: 'from-amber-50 to-orange-50', border: 'border-amber-100', icon: 'text-amber-600', iconBg: 'bg-amber-100', badge: 'bg-amber-50 text-amber-700 ring-amber-600/20', hoverBorder: 'hover:border-amber-300' },
      emerald: { bg: 'from-emerald-50 to-teal-50', border: 'border-emerald-100', icon: 'text-emerald-600', iconBg: 'bg-emerald-100', badge: 'bg-emerald-50 text-emerald-700 ring-emerald-600/20', hoverBorder: 'hover:border-emerald-300' },
    };

    const roleBadge = (role) => {
      const colorMap = { 'Checklist Maker': 'cyan', 'Approver': 'amber', 'Applier': 'emerald' };
      const c = roleColors[colorMap[role]] || roleColors.cyan;
      return (
        <span className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-semibold ring-1 ring-inset ${c.badge}`}>
          {role}
        </span>
      );
    };

    return (
      <div className="p-8">
        {/* Header */}
        <div className="flex items-center justify-between mb-8">
          <div>
            <h2 className="text-2xl font-bold text-gray-900 tracking-tight">Users & Roles</h2>
            <p className="text-sm text-gray-500 mt-1">Manage team members and configure role-based access for the checklist workflow</p>
          </div>
          <button onClick={() => setIsModalOpen(true)} className="inline-flex items-center gap-2 px-5 py-2.5 bg-cyan-600 text-white text-sm font-semibold rounded-xl hover:bg-cyan-700 shadow-lg shadow-cyan-500/25 transition-all duration-200 hover:shadow-xl cursor-pointer active:scale-[0.98]">
            <Plus className="w-4 h-4" />
            Create User
          </button>
        </div>

        {/* Workflow Banner */}
        <div className="bg-slate-900 rounded-2xl p-6 mb-8 text-white">
          <p className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-3">Checklist Workflow</p>
          <div className="flex items-center gap-3">
            <div className="flex items-center gap-2.5 bg-white/10 rounded-xl px-4 py-2.5">
              <PenTool className="w-4 h-4 text-cyan-400" />
              <span className="text-sm font-semibold">Maker</span>
            </div>
            <div className="flex items-center">
              <div className="w-8 h-px bg-slate-600" />
              <ChevronRight className="w-4 h-4 text-slate-500 -ml-1" />
            </div>
            <div className="flex items-center gap-2.5 bg-white/10 rounded-xl px-4 py-2.5">
              <UserCheck className="w-4 h-4 text-amber-400" />
              <div>
                <span className="text-sm font-semibold">Approver</span>
                <p className="text-[10px] text-slate-400 -mt-0.5">Schedules publish date & time</p>
              </div>
            </div>
            <div className="flex items-center">
              <div className="w-8 h-px bg-slate-600" />
              <ChevronRight className="w-4 h-4 text-slate-500 -ml-1" />
            </div>
            <div className="flex items-center gap-2.5 bg-white/10 rounded-xl px-4 py-2.5">
              <PlayCircle className="w-4 h-4 text-emerald-400" />
              <div>
                <span className="text-sm font-semibold">Applier</span>
                <p className="text-[10px] text-slate-400 -mt-0.5">Reviews & deploys to live</p>
              </div>
            </div>
          </div>
        </div>

        {/* Role Cards */}
        <div className="grid grid-cols-1 md:grid-cols-3 gap-5 mb-10">
          {rolesData.map((role) => {
            const c = roleColors[role.color];
            const Icon = role.icon;
            return (
              <div
                key={role.key}
                className={`bg-white rounded-2xl border ${c.border} ${c.hoverBorder} p-6 transition-all duration-300 hover:shadow-lg`}
              >
                <div className="flex items-start justify-between mb-4">
                  <div className={`w-11 h-11 rounded-2xl ${c.iconBg} flex items-center justify-center`}>
                    <Icon className={`w-5 h-5 ${c.icon}`} />
                  </div>
                  <span className="text-xs font-semibold text-gray-400">{role.userCount} users</span>
                </div>
                <h3 className="text-base font-semibold text-gray-900 mb-1">{role.title}</h3>
                <p className="text-sm text-gray-500 mb-4 leading-relaxed">{role.description}</p>

                {/* Approver-specific: scheduled publish callout */}
                {role.key === 'approver' && (
                  <div className="bg-amber-50 rounded-xl p-3.5 mb-4 border border-amber-100">
                    <div className="flex items-center gap-2 mb-2">
                      <Calendar className="w-3.5 h-3.5 text-amber-600" />
                      <p className="text-xs font-semibold text-amber-800">Scheduled Publishing</p>
                    </div>
                    <p className="text-[11px] text-amber-700 leading-relaxed">
                      Approvers can set a specific date and time for the checklist to go live, ensuring coordinated rollouts.
                    </p>
                  </div>
                )}

                <div className="space-y-2">
                  {role.permissions.map((perm) => (
                    <div key={perm} className="flex items-center gap-2">
                      <CheckCircle2 className={`w-3.5 h-3.5 ${c.icon} flex-shrink-0`} />
                      <span className="text-xs text-gray-600">{perm}</span>
                    </div>
                  ))}
                </div>
              </div>
            );
          })}
        </div>

        {/* Users Table */}
        <div>
          <div className="flex items-center justify-between mb-4">
            <h3 className="text-lg font-semibold text-gray-900">Team Members</h3>
            <span className="text-xs text-gray-400 font-medium">{USERS_DATA.length} members</span>
          </div>
          <div className="bg-white rounded-2xl border border-gray-200 overflow-hidden shadow-sm">
            <table className="w-full">
              <thead>
                <tr className="bg-gray-50 border-b border-gray-200">
                  <th className="text-left text-xs font-semibold text-gray-500 uppercase tracking-wider px-6 py-3">User</th>
                  <th className="text-left text-xs font-semibold text-gray-500 uppercase tracking-wider px-6 py-3">Role</th>
                  <th className="text-left text-xs font-semibold text-gray-500 uppercase tracking-wider px-6 py-3">Status</th>
                  <th className="text-left text-xs font-semibold text-gray-500 uppercase tracking-wider px-6 py-3">Last Active</th>
                  <th className="text-right text-xs font-semibold text-gray-500 uppercase tracking-wider px-6 py-3">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {usersList.map((u) => (
                  <tr key={u.id} className="hover:bg-cyan-50/30 transition-colors group">
                    <td className="px-6 py-4">
                      <div className="flex items-center gap-3">
                        <div className={`w-9 h-9 rounded-full ${u.avatarColor} flex items-center justify-center text-slate-600 font-semibold text-xs shadow-sm`}>
                          {u.avatar}
                        </div>
                        <div>
                          <p className="text-sm font-medium text-gray-900">{u.name}</p>
                          <p className="text-xs text-gray-400">{u.email}</p>
                        </div>
                      </div>
                    </td>
                    <td className="px-6 py-4">{roleBadge(u.role)}</td>
                    <td className="px-6 py-4">
                      {u.status === 'Active' ? (
                        <span className="inline-flex items-center gap-1.5 text-xs font-medium text-emerald-600">
                          <span className="w-1.5 h-1.5 rounded-full bg-emerald-500" />
                          Active
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1.5 text-xs font-medium text-gray-400">
                          <span className="w-1.5 h-1.5 rounded-full bg-gray-400" />
                          Inactive
                        </span>
                      )}
                    </td>
                    <td className="px-6 py-4 text-sm text-gray-500">{u.lastActive}</td>
                    <td className="px-6 py-4 text-right">
                      <div className="flex items-center justify-end gap-2 opacity-0 group-hover:opacity-100 transition">
                        <button className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-gray-500 bg-white border border-gray-200 rounded-lg hover:text-cyan-600 hover:border-cyan-300 hover:bg-cyan-50 transition-all cursor-pointer">
                          <Edit3 className="w-3 h-3" />
                          Edit
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        {/* Create User Modal */}
        {isModalOpen && (
          <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/40 backdrop-blur-sm">
            <div className="bg-white rounded-3xl w-full max-w-md p-6 shadow-2xl relative">
              <button onClick={() => setIsModalOpen(false)} className="absolute top-4 right-4 p-2 text-gray-400 hover:text-gray-600 rounded-full hover:bg-gray-100">
                <X className="w-5 h-5" />
              </button>
              <h3 className="text-xl font-bold text-gray-900 mb-6">Create New User</h3>
              {errorMsg && <div className="mb-4 p-3 bg-red-50 text-red-600 text-sm rounded-lg border border-red-100">{errorMsg}</div>}
              
              <form onSubmit={handleCreateUser} className="space-y-4">
                <div>
                  <label className="block text-sm font-semibold text-gray-700 mb-1">Username</label>
                  <input type="text" required value={newUser.username} onChange={e => setNewUser({...newUser, username: e.target.value})} className="w-full px-4 py-2 border border-gray-200 rounded-xl focus:ring-2 focus:ring-cyan-500/20 focus:border-cyan-500 outline-none" />
                </div>
                <div>
                  <label className="block text-sm font-semibold text-gray-700 mb-1">Password</label>
                  <input type="password" required value={newUser.password} onChange={e => setNewUser({...newUser, password: e.target.value})} className="w-full px-4 py-2 border border-gray-200 rounded-xl focus:ring-2 focus:ring-cyan-500/20 focus:border-cyan-500 outline-none" />
                </div>
                <div>
                  <label className="block text-sm font-semibold text-gray-700 mb-1">Role</label>
                  <select value={newUser.role} onChange={e => setNewUser({...newUser, role: e.target.value})} className="w-full px-4 py-2 border border-gray-200 rounded-xl focus:ring-2 focus:ring-cyan-500/20 focus:border-cyan-500 outline-none">
                    <option value="verifier">Verifier (User Portal)</option>
                    <option value="maker">Maker (Admin)</option>
                    <option value="approver">Approver (Admin)</option>
                    <option value="applier">Applier (Admin)</option>
                    <option value="super_admin">Super Admin (Admin)</option>
                  </select>
                </div>
                <div className="flex gap-3 mt-6">
                  <button type="button" onClick={() => setIsModalOpen(false)} className="flex-1 px-4 py-2 bg-gray-50 text-gray-600 font-semibold rounded-xl hover:bg-gray-100">Cancel</button>
                  <button type="submit" className="flex-1 px-4 py-2 bg-cyan-600 text-white font-semibold rounded-xl hover:bg-cyan-700">Create User</button>
                </div>
              </form>
            </div>
          </div>
        )}
      </div>
    );
  };

  /* ─────────────────────────── PLACEHOLDER VIEWS ─────────────────────────── */

  const PlaceholderView = ({ title, description, icon: Icon }) => (
    <div className="p-8 flex flex-col items-center justify-center min-h-[60vh]">
      <div className="w-20 h-20 rounded-3xl bg-slate-100 border border-slate-200 flex items-center justify-center mb-6">
        <Icon className="w-10 h-10 text-slate-400" />
      </div>
      <h2 className="text-xl font-bold text-gray-900 mb-2">{title}</h2>
      <p className="text-sm text-gray-500 max-w-md text-center">{description}</p>
    </div>
  );

  /* ─────────────────────────── RENDER ─────────────────────────── */

  const AdminCasesView = () => {
    const [cases, setCases] = useState([]);
    const [loading, setLoading] = useState(true);
    const [reviewingCase, setReviewingCase] = useState(null);
    const [note, setNote] = useState("");

    useEffect(() => {
      fetch('/api/admin/cases', {
        headers: { 'Authorization': `Bearer ${localStorage.getItem('hl_token')}` }
      })
      .then(r => r.json())
      .then(data => {
        if (data.cases) {
          if (user && user.role === 'maker') {
            setCases(data.cases.filter(c => c.user_status === 'rejected' || c.admin_status === 'rejected'));
          } else {
            setCases(data.cases);
          }
        }
        setLoading(false);
      })
      .catch(() => setLoading(false));
    }, []);

    const submitReview = async (action) => {
      if (!note && action === 'reject') {
        alert("Note is mandatory for rejection.");
        return;
      }
      try {
        const res = await fetch(`/api/admin/cases/${reviewingCase}/review`, {
          method: 'POST',
          headers: { 
            'Content-Type': 'application/json',
            'Authorization': `Bearer ${localStorage.getItem('hl_token')}`
          },
          body: JSON.stringify({ action, note })
        });
        if (res.ok) {
          alert(`Case ${action}ed successfully!`);
          setCases(cases.map(c => c.id === reviewingCase ? { ...c, admin_status: action } : c));
          setReviewingCase(null);
          setNote("");
        } else {
          alert('Failed to submit review');
        }
      } catch (e) {
        alert('Error: ' + e.message);
      }
    };

    return (
      <div className="p-8">
        <h2 className="text-2xl font-bold text-gray-900 mb-6">Case Reviews Pipeline</h2>
        
        {loading ? (
          <div className="flex justify-center p-12"><div className="w-8 h-8 rounded-full border-4 border-cyan-200 border-t-cyan-600 animate-spin" /></div>
        ) : cases.length === 0 ? (
          <div className="bg-white rounded-2xl border border-gray-200 p-12 text-center shadow-sm">
            <Shield className="w-12 h-12 text-cyan-400 mx-auto mb-4" />
            <h3 className="text-xl font-bold text-gray-900">No Cases Found</h3>
            <p className="text-gray-500 mt-2">There are no cases processed by users yet.</p>
          </div>
        ) : (
          <div className="bg-white rounded-2xl border border-gray-200 overflow-hidden shadow-sm">
            <table className="w-full">
              <thead>
                <tr className="bg-gray-50 border-b border-gray-200">
                  <th className="text-left text-xs font-semibold text-gray-500 uppercase tracking-wider px-6 py-4">Case ID</th>
                  <th className="text-left text-xs font-semibold text-gray-500 uppercase tracking-wider px-6 py-4">User Status</th>
                  <th className="text-left text-xs font-semibold text-gray-500 uppercase tracking-wider px-6 py-4">Admin Status</th>
                  <th className="text-right text-xs font-semibold text-gray-500 uppercase tracking-wider px-6 py-4">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {cases.map((c) => (
                  <tr key={c.id} className="hover:bg-gray-50">
                    <td className="px-6 py-4 text-sm font-medium text-gray-900">{c.id}</td>
                    <td className="px-6 py-4">
                      <span className={`inline-flex px-2 py-1 rounded-md text-[11px] font-semibold capitalize ${
                        c.user_status === 'rejected' ? 'bg-red-100 text-red-700' :
                        c.user_status === 'approved' ? 'bg-emerald-100 text-emerald-700' : 'bg-gray-100 text-gray-600'
                      }`}>
                        {c.user_status}
                      </span>
                    </td>
                    <td className="px-6 py-4">
                      <span className={`inline-flex px-2 py-1 rounded-md text-[11px] font-semibold capitalize ${
                        c.admin_status === 'reject' ? 'bg-red-100 text-red-700' :
                        c.admin_status === 'approve' ? 'bg-emerald-100 text-emerald-700' : 'bg-gray-100 text-gray-600'
                      }`}>
                        {c.admin_status}
                      </span>
                    </td>
                    <td className="px-6 py-4 text-right">
                      {(c.user_status === 'rejected' && c.admin_status === 'pending') ? (
                        <button onClick={() => setReviewingCase(c.id)} className="text-xs font-semibold text-cyan-600 hover:text-cyan-800">Review</button>
                      ) : (
                        <span className="text-xs text-gray-400">Done</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {reviewingCase && (
          <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/40 backdrop-blur-sm">
            <div className="bg-white rounded-3xl w-full max-w-md p-6 shadow-2xl relative">
              <button onClick={() => setReviewingCase(null)} className="absolute top-4 right-4 p-2 text-gray-400 hover:text-gray-600 rounded-full hover:bg-gray-100">
                <X className="w-5 h-5" />
              </button>
              <h3 className="text-lg font-bold text-gray-900 mb-2">Review Rejected Case</h3>
              <p className="text-sm text-gray-500 mb-4">{reviewingCase}</p>
              
              <div className="mb-4">
                <label className="block text-sm font-medium text-gray-700 mb-1">Admin Note <span className="text-red-500">*</span></label>
                <textarea 
                  className="w-full px-4 py-2 border border-gray-300 rounded-xl focus:ring-2 focus:ring-cyan-500 focus:border-cyan-500" 
                  rows="3" 
                  value={note}
                  onChange={e => setNote(e.target.value)}
                  placeholder="Enter reason for approval or rejection..."
                />
              </div>
              
              <div className="flex gap-3 mt-6">
                <button onClick={() => submitReview('reject')} className="flex-1 px-4 py-2 bg-red-50 text-red-600 font-semibold rounded-xl hover:bg-red-100">Confirm Reject</button>
                <button onClick={() => submitReview('approve')} className="flex-1 px-4 py-2 bg-emerald-600 text-white font-semibold rounded-xl hover:bg-emerald-700">Override & Approve</button>
              </div>
            </div>
          </div>
        )}
      </div>
    );
  };

  const AuditLogsView = () => {
    const [logs, setLogs] = useState([]);
    const [loading, setLoading] = useState(true);
    const [tab, setTab] = useState('Loans');

    useEffect(() => {
      const category = tab === 'Loans' ? 'loan_override' : 'checklist';
      fetch(`/api/admin/audit-logs?category=${category}`, {
        headers: { 'Authorization': `Bearer ${localStorage.getItem('hl_token')}` }
      })
      .then(r => r.json())
      .then(data => {
        if (data.logs) setLogs(data.logs);
        setLoading(false);
      })
      .catch(() => setLoading(false));
    }, [tab]);

    const formatIST = (istString) => {
      if (!istString) return '-';
      const normalized = istString.includes('T') ? istString : istString.replace(' ', 'T') + '+05:30';
      const date = new Date(normalized);
      return date.toLocaleString('en-IN', { timeZone: 'Asia/Kolkata', dateStyle: 'medium', timeStyle: 'short' });
    };

    return (
      <div className="p-8">
        <h2 className="text-2xl font-bold text-gray-900 mb-6">Audit Logs</h2>
        
        <div className="flex gap-4 mb-6 border-b border-gray-200 pb-2">
          {['Loans', 'Checklists'].map(t => (
            <button
              key={t}
              onClick={() => { setTab(t); setLoading(true); }}
              className={`px-4 py-2 font-semibold text-sm rounded-t-lg transition-colors ${tab === t ? 'text-cyan-600 border-b-2 border-cyan-600 bg-cyan-50' : 'text-gray-500 hover:text-gray-700 hover:bg-gray-50'}`}
            >
              {t}
            </button>
          ))}
        </div>

        {loading ? (
          <div className="flex justify-center p-12"><div className="w-8 h-8 rounded-full border-4 border-cyan-200 border-t-cyan-600 animate-spin" /></div>
        ) : logs.length === 0 ? (
          <div className="bg-white rounded-2xl border border-gray-200 p-12 text-center shadow-sm">
            <ScrollText className="w-12 h-12 text-cyan-400 mx-auto mb-4" />
            <h3 className="text-xl font-bold text-gray-900">No Logs Found</h3>
            <p className="text-gray-500 mt-2">There are no audit logs for {tab.toLowerCase()} yet.</p>
          </div>
        ) : (
          <div className="bg-white rounded-2xl border border-gray-200 overflow-hidden shadow-sm">
            <table className="w-full">
              <thead>
                <tr className="bg-gray-50 border-b border-gray-200">
                  <th className="text-left text-xs font-semibold text-gray-500 uppercase tracking-wider px-6 py-4">Timestamp (IST)</th>
                  <th className="text-left text-xs font-semibold text-gray-500 uppercase tracking-wider px-6 py-4">User</th>
                  <th className="text-left text-xs font-semibold text-gray-500 uppercase tracking-wider px-6 py-4">Action</th>
                  <th className="text-left text-xs font-semibold text-gray-500 uppercase tracking-wider px-6 py-4">Target ID</th>
                  <th className="text-left text-xs font-semibold text-gray-500 uppercase tracking-wider px-6 py-4">Details</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {logs.map((log) => (
                  <tr key={log.id} className="hover:bg-gray-50">
                    <td className="px-6 py-4 text-xs font-medium text-gray-900 whitespace-nowrap">{formatIST(log.created_at)}</td>
                    <td className="px-6 py-4 text-sm text-gray-700">{log.user}</td>
                    <td className="px-6 py-4">
                      <span className="inline-flex px-2 py-1 rounded-md text-[11px] font-semibold bg-gray-100 text-gray-600 uppercase">
                        {log.action.replace('_', ' ')}
                      </span>
                    </td>
                    <td className="px-6 py-4 text-xs text-gray-500">{log.target_id}</td>
                    <td className="px-6 py-4 text-xs text-gray-600 max-w-xs truncate" title={log.details}>
                      {log.details ? log.details : '-'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    );
  };

  const renderMainContent = () => {
    if (globalView === 'Coming Soon') {
      return (
        <div className="flex flex-col items-center justify-center h-full min-h-[60vh]">
          <div className="w-20 h-20 bg-cyan-100 rounded-full flex items-center justify-center mx-auto mb-6">
            <Sparkles className="w-10 h-10 text-cyan-600" />
          </div>
          <h2 className="text-3xl font-bold text-gray-900 mb-4">Coming Soon</h2>
          <p className="text-gray-500 max-w-md mx-auto text-lg text-center">We are actively building the intelligent verification pipelines for this loan product. Stay tuned!</p>
        </div>
      );
    }

    if (globalView === 'Cases') {
      return <AdminCasesView />;
    }

    if (selectedLoan) return <Workspace />;

    switch (globalView) {
      case 'Checklist':
        return <LoanGrid />;
      case 'Dashboard':
        return <PlaceholderView title="Dashboard" description="Analytics, KPIs, and a bird's-eye view of document processing activity across all loan products." icon={LayoutDashboard} />;
      case 'Users':
        return <UsersAndRolesView />;
      case 'Audit Logs':
        return <AuditLogsView />;
      case 'Settings':
        return <PlaceholderView title="Settings" description="Global configuration for AI models, notification preferences, and integration settings." icon={Settings} />;
      default:
        return <LoanGrid />;
    }
  };

  return (
    <div className="flex min-h-screen bg-slate-50 font-sans">
      <Sidebar />
      <main className="flex-1 w-full max-w-[1400px] mx-auto p-8 overflow-y-auto">
        {renderMainContent()}
      </main>
      <EditModal />
    </div>
  );
}
