import { useState, useEffect } from 'react';
import { Shield, ArrowRight, AlertCircle, Sparkles } from 'lucide-react';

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
    <div className="relative min-h-screen flex items-center justify-center overflow-hidden bg-slate-900 font-sans selection:bg-cyan-500/30">
      
      {/* Animated Mesh Gradient Background */}
      <div className="absolute inset-0 z-0">
        <div className="absolute top-0 left-1/4 w-[800px] h-[800px] bg-cyan-600/40 rounded-full mix-blend-screen filter blur-[120px] animate-soft-pulse opacity-70"></div>
        <div className="absolute bottom-0 right-1/4 w-[600px] h-[600px] bg-yellow-500/30 rounded-full mix-blend-screen filter blur-[100px] animate-soft-pulse opacity-60" style={{ animationDelay: '1s' }}></div>
        <div className="absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 w-[900px] h-[900px] bg-cyan-400/20 rounded-full mix-blend-screen filter blur-[140px] animate-soft-pulse" style={{ animationDelay: '2s' }}></div>
      </div>

      {/* Decorative Grid Overlay */}
      <div className="absolute inset-0 z-0 bg-[linear-gradient(to_right,#ffffff0a_1px,transparent_1px),linear-gradient(to_bottom,#ffffff0a_1px,transparent_1px)] bg-[size:4rem_4rem] [mask-image:radial-gradient(ellipse_60%_60%_at_50%_50%,#000_70%,transparent_100%)]"></div>

      {/* Login Card */}
      <div className="relative z-10 w-full max-w-md p-8 sm:p-10 mx-4">
        <div className="glass-dark rounded-[2.5rem] p-8 sm:p-10 shadow-2xl shadow-cyan-900/20 border border-white/10 relative overflow-hidden">
          
          {/* Subtle top glow on card */}
          <div className="absolute top-0 inset-x-0 h-px bg-gradient-to-r from-transparent via-cyan-400/50 to-transparent"></div>

          <div className="text-center mb-10">
            <div className="inline-flex items-center justify-center w-16 h-16 rounded-2xl bg-gradient-to-br from-cyan-400/20 to-yellow-600/20 border border-white/10 mb-6 shadow-lg backdrop-blur-md">
              <Shield className="w-8 h-8 text-cyan-400" strokeWidth={1.5} />
            </div>
            <h1 className="text-3xl font-bold text-white tracking-tight mb-2">VeriDoc <span className="text-cyan-400">AI</span></h1>
            <p className="text-slate-400 text-sm font-medium">Intelligent Verification Platform</p>
          </div>

          <form onSubmit={handleSubmit} className="space-y-6">
            {error && (
              <div className="flex items-start gap-3 p-4 rounded-2xl bg-red-500/10 border border-red-500/20 animate-fadeIn">
                <AlertCircle className="w-5 h-5 text-red-400 flex-shrink-0 mt-0.5" />
                <p className="text-red-200 text-sm font-medium leading-relaxed">{error}</p>
              </div>
            )}
            
            <div className="space-y-5">
              <div className="group">
                <label className="block text-xs font-semibold tracking-wider text-slate-400 uppercase mb-2 ml-1 transition-colors group-focus-within:text-cyan-400">Username</label>
                <div className="relative">
                  <input
                    type="text"
                    required
                    value={username}
                    onChange={e => setUsername(e.target.value)}
                    className="w-full px-5 py-4 rounded-2xl bg-slate-900/50 border border-white/10 text-white placeholder:text-slate-500 focus:bg-slate-900/80 focus:border-cyan-400/50 focus:ring-1 focus:ring-cyan-400/50 transition-all outline-none"
                    placeholder="Enter your ID"
                  />
                </div>
              </div>
              
              <div className="group">
                <label className="block text-xs font-semibold tracking-wider text-slate-400 uppercase mb-2 ml-1 transition-colors group-focus-within:text-cyan-400">Password</label>
                <div className="relative">
                  <input
                    type="password"
                    required
                    value={password}
                    onChange={e => setPassword(e.target.value)}
                    className="w-full px-5 py-4 rounded-2xl bg-slate-900/50 border border-white/10 text-white placeholder:text-slate-500 focus:bg-slate-900/80 focus:border-cyan-400/50 focus:ring-1 focus:ring-cyan-400/50 transition-all outline-none tracking-widest"
                    placeholder="••••••••"
                  />
                </div>
              </div>
            </div>

            <button
              type="submit"
              disabled={loading}
              className="group relative w-full flex items-center justify-center gap-3 px-5 py-4 bg-gradient-to-r from-cyan-600 to-yellow-500 text-slate-900 font-bold rounded-2xl hover:from-cyan-500 hover:to-yellow-400 transition-all cursor-pointer disabled:opacity-70 disabled:cursor-not-allowed shadow-[0_0_40px_-10px_rgba(60,196,218,0.5)] hover:shadow-[0_0_60px_-15px_rgba(60,196,218,0.7)] overflow-hidden"
            >
              <div className="absolute inset-0 bg-white/20 translate-y-full group-hover:translate-y-0 transition-transform duration-300 ease-out"></div>
              <span className="relative flex items-center gap-2">
                {loading ? 'Authenticating...' : 'Secure Sign In'}
                {!loading && <ArrowRight className="w-4 h-4 group-hover:translate-x-1 transition-transform" strokeWidth={2.5} />}
              </span>
            </button>
          </form>
          
          <div className="mt-8 text-center flex items-center justify-center gap-2 text-slate-500 text-xs font-medium">
            <Sparkles className="w-3.5 h-3.5 text-yellow-500" />
            <span>Powered by LTFS Architecture</span>
          </div>
        </div>
      </div>
    </div>
  );
}
