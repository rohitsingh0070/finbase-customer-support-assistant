import { useCallback, useEffect, useState } from "react";
import { fetchAdminUsers, updateAdminUser } from "../../services/api.js";
import ErrorMessage from "../ErrorMessage.jsx";

function AdminUsers({ currentUserId }) {
  const [users, setUsers] = useState([]);
  const [total, setTotal] = useState(0);
  const [search, setSearch] = useState("");
  const [roleFilter, setRoleFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState(null);

  const loadUsers = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetchAdminUsers({
        search: search.trim() || undefined,
        role: roleFilter || undefined,
        is_active: statusFilter === "" ? undefined : statusFilter === "true",
        page,
        page_size: 15,
      });
      setUsers(res.users || []);
      setTotal(res.total || 0);
    } catch (err) {
      setError(err?.message || "Failed to load users.");
    } finally {
      setLoading(false);
    }
  }, [search, roleFilter, statusFilter, page]);

  useEffect(() => {
    loadUsers();
  }, [loadUsers]);

  const handleUpdate = async (user, payload, confirmMsg) => {
    if (!window.confirm(confirmMsg)) return;
    setError(null);
    setNotice(null);
    try {
      await updateAdminUser(user.id, payload);
      setNotice(`Updated account for ${user.email}.`);
      await loadUsers();
    } catch (err) {
      setError(err?.message || "Failed to update user.");
    }
  };

  return (
    <div className="admin-section">
      <ErrorMessage message={error} onDismiss={() => setError(null)} />
      {notice && <div className="success-banner">{notice}</div>}

      <div className="admin-filters">
        <input
          type="search"
          placeholder="Search name or email..."
          value={search}
          onChange={(e) => {
            setPage(1);
            setSearch(e.target.value);
          }}
        />
        <select
          value={roleFilter}
          onChange={(e) => {
            setPage(1);
            setRoleFilter(e.target.value);
          }}
        >
          <option value="">All roles</option>
          <option value="user">User</option>
          <option value="admin">Admin</option>
        </select>
        <select
          value={statusFilter}
          onChange={(e) => {
            setPage(1);
            setStatusFilter(e.target.value);
          }}
        >
          <option value="">All statuses</option>
          <option value="true">Active</option>
          <option value="false">Inactive</option>
        </select>
      </div>

      {loading ? (
        <p className="admin-empty">Loading users...</p>
      ) : users.length === 0 ? (
        <p className="admin-empty">No matching users found.</p>
      ) : (
        <div className="md-table-wrap">
          <table className="md-table">
            <thead>
              <tr>
                <th>Name</th>
                <th>Email</th>
                <th>Role</th>
                <th>Status</th>
                <th>Registered</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {users.map((u) => (
                <tr key={u.id}>
                  <td>{u.full_name}</td>
                  <td>{u.email}</td>
                  <td>
                    <span className="doc-status">{u.role}</span>
                  </td>
                  <td>
                    <span className={`doc-status ${u.is_active ? "doc-status--completed" : "doc-status--failed"}`}>
                      {u.is_active ? "Active" : "Inactive"}
                    </span>
                  </td>
                  <td>{new Date(u.created_at).toLocaleDateString()}</td>
                  <td className="admin-actions">
                    <button
                      type="button"
                      className="admin-btn-sm"
                      onClick={() =>
                        handleUpdate(
                          u,
                          { role: u.role === "admin" ? "user" : "admin" },
                          `Change role for ${u.email} to ${u.role === "admin" ? "user" : "admin"}?`
                        )
                      }
                    >
                      Make {u.role === "admin" ? "User" : "Admin"}
                    </button>
                    {u.id !== currentUserId && (
                      <button
                        type="button"
                        className="admin-btn-sm"
                        onClick={() =>
                          handleUpdate(
                            u,
                            { is_active: !u.is_active },
                            `${u.is_active ? "Deactivate" : "Activate"} account for ${u.email}?`
                          )
                        }
                      >
                        {u.is_active ? "Deactivate" : "Activate"}
                      </button>
                    )}
                  </td>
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

export default AdminUsers;
