import { useState, useEffect } from 'react';
import { Shield, ArrowRight, AlertCircle, Sparkles, User, Lock } from 'lucide-react';

export default function Login({ onLogin }) {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setLoading(true);
    setError('');

    try {
      const res = await fetch('/api/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username, password }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Login failed');
      
      localStorage.setItem('hl_token', data.token);
      localStorage.setItem('hl_user', JSON.stringify(data.user));
      onLogin(data.user);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="relative min-h-screen flex items-center justify-center overflow-hidden bg-slate-50 font-sans selection:bg-cyan-500/20">
      
      {/* Animated Abstract Background Shapes */}
      <div className="absolute inset-0 z-0 overflow-hidden pointer-events-none">
        <div className="absolute -top-[20%] -left-[10%] w-[800px] h-[800px] bg-gradient-to-br from-cyan-100 to-transparent rounded-full blur-3xl opacity-60 animate-soft-pulse"></div>
        <div className="absolute top-[20%] -right-[10%] w-[600px] h-[600px] bg-gradient-to-bl from-amber-100 to-transparent rounded-full blur-3xl opacity-50 animate-soft-pulse" style={{ animationDelay: '1s' }}></div>
        <div className="absolute -bottom-[20%] left-[20%] w-[900px] h-[900px] bg-gradient-to-tr from-blue-100 to-transparent rounded-full blur-3xl opacity-50 animate-soft-pulse" style={{ animationDelay: '2s' }}></div>
      </div>

      {/* Decorative Grid Overlay */}
      <div className="absolute inset-0 z-0 bg-[linear-gradient(to_right,#8080800a_1px,transparent_1px),linear-gradient(to_bottom,#8080800a_1px,transparent_1px)] bg-[size:4rem_4rem] [mask-image:radial-gradient(ellipse_60%_60%_at_50%_50%,#000_70%,transparent_100%)] pointer-events-none"></div>

      {/* Login Card */}
      <div className="relative z-10 w-full max-w-[620px] p-6 sm:p-8 mx-4">
        <div className="bg-white/80 backdrop-blur-xl rounded-[2.5rem] p-8 sm:p-10 shadow-[0_8px_30px_rgb(0,0,0,0.04)] border border-slate-200/60 relative overflow-hidden group/card transition-all duration-500 hover:shadow-[0_8px_40px_rgb(0,0,0,0.08)]">
          
          {/* Subtle top glow on card */}
          <div className="absolute top-0 inset-x-0 h-1 bg-gradient-to-r from-cyan-400 via-amber-400 to-cyan-400 opacity-80"></div>

          <div className="text-center mb-10 mt-2">
            <div className="inline-flex items-center justify-center w-16 h-16 rounded-2xl bg-gradient-to-br from-cyan-50 to-blue-50 border border-cyan-100 mb-6 shadow-sm group-hover/card:scale-110 transition-transform duration-500 ease-out">
              <Shield className="w-8 h-8 text-cyan-600" strokeWidth={1.5} />
            </div>
            <h1 className="text-3xl font-bold text-slate-800 tracking-tight mb-2">VeriDoc <span className="text-cyan-600">AI</span></h1>
            <p className="text-slate-500 text-sm font-medium">Intelligent Verification Platform</p>
          </div>

          <form onSubmit={handleSubmit} className="space-y-6">
            {error && (
              <div className="flex items-start gap-3 p-4 rounded-2xl bg-red-50 border border-red-100 animate-fadeIn">
                <AlertCircle className="w-5 h-5 text-red-500 flex-shrink-0 mt-0.5" />
                <p className="text-red-700 text-sm font-medium leading-relaxed">{error}</p>
              </div>
            )}
            
            <div className="space-y-4">
              <div className="group">
                <label className="block text-xs font-semibold tracking-wider text-slate-500 uppercase mb-2 ml-1 transition-colors group-focus-within:text-cyan-600">Username</label>
                <div className="relative flex items-center">
                  <div className="absolute left-4 text-slate-400 group-focus-within:text-cyan-500 transition-colors">
                    <User className="w-5 h-5" />
                  </div>
                  <input
                    type="text"
                    required
                    value={username}
                    onChange={e => setUsername(e.target.value)}
                    className="w-full pl-12 pr-5 py-3.5 rounded-2xl bg-slate-50/50 border border-slate-200 text-slate-800 placeholder:text-slate-400 focus:bg-white focus:border-cyan-400 focus:ring-4 focus:ring-cyan-400/10 transition-all outline-none"
                    placeholder="Enter your ID"
                  />
                </div>
              </div>
              
              <div className="group">
                <label className="block text-xs font-semibold tracking-wider text-slate-500 uppercase mb-2 ml-1 transition-colors group-focus-within:text-cyan-600">Password</label>
                <div className="relative flex items-center">
                  <div className="absolute left-4 text-slate-400 group-focus-within:text-cyan-500 transition-colors">
                    <Lock className="w-5 h-5" />
                  </div>
                  <input
                    type="password"
                    required
                    value={password}
                    onChange={e => setPassword(e.target.value)}
                    className="w-full pl-12 pr-5 py-3.5 rounded-2xl bg-slate-50/50 border border-slate-200 text-slate-800 placeholder:text-slate-400 focus:bg-white focus:border-cyan-400 focus:ring-4 focus:ring-cyan-400/10 transition-all outline-none tracking-widest"
                    placeholder="••••••••"
                  />
                </div>
              </div>
            </div>

            <button
              type="submit"
              disabled={loading}
              className="group relative w-full flex items-center justify-center gap-3 px-5 py-4 bg-slate-800 text-white font-semibold rounded-2xl hover:bg-slate-700 transition-all cursor-pointer disabled:opacity-70 disabled:cursor-not-allowed shadow-md hover:shadow-xl hover:-translate-y-0.5 duration-300"
            >
              <span className="relative flex items-center gap-2">
                {loading ? 'Authenticating...' : 'Secure Sign In'}
                {!loading && <ArrowRight className="w-4 h-4 group-hover:translate-x-1 transition-transform" strokeWidth={2.5} />}
              </span>
            </button>
          </form>
          
          <div className="mt-8 text-center flex items-center justify-center gap-2 text-slate-400 text-xs font-medium">
            <Sparkles className="w-3.5 h-3.5 text-amber-500" />
            <span>Powered by LTFS Architecture</span>
          </div>
        </div>
      </div>
    </div>
  );
}
