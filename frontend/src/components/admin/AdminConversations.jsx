import { useCallback, useEffect, useState } from "react";
import { fetchAdminConversations } from "../../services/api.js";
import ErrorMessage from "../ErrorMessage.jsx";

function AdminConversations() {
  const [items, setItems] = useState([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetchAdminConversations(page, 15);
      setItems(res.conversations || []);
      setTotal(res.total || 0);
    } catch (err) {
      setError(err?.message || "Failed to load conversations.");
    } finally {
      setLoading(false);
    }
  }, [page]);

  useEffect(() => {
    load();
  }, [load]);

  return (
    <div className="admin-section">
      <ErrorMessage message={error} onDismiss={() => setError(null)} />
      {loading ? (
        <p className="admin-empty">Loading conversations...</p>
      ) : items.length === 0 ? (
        <p className="admin-empty">No conversations recorded yet.</p>
      ) : (
        <div className="md-table-wrap">
          <table className="md-table">
            <thead>
              <tr>
                <th>Conversation ID</th>
                <th>User</th>
                <th>Title</th>
                <th>Messages</th>
                <th>Updated</th>
              </tr>
            </thead>
            <tbody>
              {items.map((c) => (
                <tr key={c.id}>
                  <td>
                    <code>{c.id}</code>
                  </td>
                  <td>{c.user_name}</td>
                  <td>{c.title}</td>
                  <td>{c.message_count}</td>
                  <td>{new Date(c.updated_at).toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <div className="admin-pagination">
        <span>Total: {total}</span>
        <button type="button" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>
          Prev
        </button>
        <span>Page {page}</span>
        <button type="button" disabled={page * 15 >= total} onClick={() => setPage((p) => p + 1)}>
          Next
        </button>
      </div>
    </div>
  );
}

export default AdminConversations;
