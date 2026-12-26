
import { useState } from 'react';

function Register({ onLoginClick }) {
  const [form, setForm] = useState({
    username: '',
    email: '',
    password: '',
  });

  const [message, setMessage] = useState('');

  const handleChange = (e) => {
    setForm({ ...form, [e.target.name]: e.target.value });
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setMessage('');

    try {
      const response = await fetch(
        'http://127.0.0.1:8000/api/auth/register/',
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(form),
        }
      );

      const data = await response.json();

      if (response.ok) {
        setMessage('Registration successful! Please log in.');
        setForm({ username: '', email: '', password: '' });
      } else {
        setMessage(Object.values(data).flat().join(' '));
      }
    } catch {
      setMessage('Unable to connect to the server.');
    }
  };

  return (
    <div className="auth-container">
      <form className="auth-card" onSubmit={handleSubmit}>
        <h1>Create Account</h1>
        <p>Register as a candidate</p>

        <input
          name="username"
          placeholder="Username"
          value={form.username}
          onChange={handleChange}
          required
        />

        <input
          name="email"
          type="email"
          placeholder="Email address"
          value={form.email}
          onChange={handleChange}
          required
        />

        <input
          name="password"
          type="password"
          placeholder="Password (minimum 8 characters)"
          value={form.password}
          onChange={handleChange}
          minLength="8"
          required
        />

        <button type="submit">Register</button>

        {message && <p className="message">{message}</p>}

        <p>
          Already have an account?{' '}
          <span onClick={onLoginClick}>Login</span>
        </p>
      </form>
    </div>
  );
}

export default Register;
