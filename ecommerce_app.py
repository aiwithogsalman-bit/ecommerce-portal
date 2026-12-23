import streamlit as st
import psycopg2
import pandas as pd

# Update password to match your pgAdmin 4 / PostgreSQL setup
DB_CONFIG = {
  DB_CONFIG = {
    "dbname": st.secrets["DB_NAME"],
    "user": st.secrets["DB_USER"],
    "password": st.secrets["DB_PASSWORD"],
    "host": st.secrets["DB_HOST"],
    "port": st.secrets["DB_PORT"],
}

}

def get_conn():
    return psycopg2.connect(**DB_CONFIG)

st.set_page_config(page_title="E-Commerce Admin Portal", page_icon="🛍️", layout="wide")

# Custom styling for cleaner cards
st.markdown("""
    <style>
    .stMetric {
        background-color: #f8f9fa;
        padding: 15px;
        border-radius: 10px;
        border: 1px solid #e0e0e0;
    }
    </style>
""", unsafe_allow_html=True)

# Sidebar Navigation
st.sidebar.image("https://cdn-icons-png.flaticon.com/512/3081/3081559.png", width=70)
st.sidebar.title("Brand Portal")
page = st.sidebar.radio(
    "Navigate to:",
    ["📊 Dashboard", "🛒 Create Order", "➕ Add Product", "👤 Add Customer", "📂 Add Category", "🗄️ View All Tables"]
)

st.sidebar.divider()
st.sidebar.caption("Connected to PostgreSQL: `ecommerce_db`")

# --- PAGE 1: DASHBOARD ---
if page == "📊 Dashboard":
    st.title("🛍️ E-Commerce Brand Dashboard")
    st.write("Live overview synced directly with PostgreSQL (`ecommerce_db`).")

    try:
        conn = get_conn()
        prod_count = pd.read_sql("SELECT COUNT(*) FROM products;", conn).iloc[0, 0]
        cust_count = pd.read_sql("SELECT COUNT(*) FROM customers;", conn).iloc[0, 0]
        order_count = pd.read_sql("SELECT COUNT(*) FROM orders;", conn).iloc[0, 0]
        revenue = pd.read_sql("SELECT COALESCE(SUM(total_amount), 0) FROM orders WHERE status != 'Cancelled';", conn).iloc[0, 0]
        products_df = pd.read_sql("""
            SELECT p.product_name, p.price, p.stock_quantity, p.sku, c.category_name
            FROM products p
            LEFT JOIN categories c ON p.category_id = c.category_id
            ORDER BY p.product_id DESC;
        """, conn)
        conn.close()

        # KPI Metrics Row
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Total Products", prod_count)
        m2.metric("Total Customers", cust_count)
        m3.metric("Total Orders", order_count)
        m4.metric("Total Revenue", f"PKR {revenue:,.0f}")

        st.divider()
        st.subheader("👕 Current Product Catalog")
        # Visual Product Cards
        cols = st.columns(3)
        for idx, row in products_df.iterrows():
            with cols[idx % 3]:
                with st.container(border=True):
                    st.markdown(f"#### {row['product_name']}")
                    st.caption(f"Category: {row['category_name'] or 'General'} | SKU: `{row['sku'] or 'N/A'}`")
                    st.write(f"**Price:** PKR {row['price']:,.0f}")
                    if row['stock_quantity'] <= 5:
                        st.error(f"Low Stock: {row['stock_quantity']} left")
                    else:
                        st.success(f"In Stock: {row['stock_quantity']}")

    except Exception as e:
        st.error(f"Database connection error: {e}")

# --- PAGE 2: CREATE ORDER (Writes to orders + order_items + updates stock) ---
elif page == "🛒 Create Order":
    st.title("🛒 Create New Order")
    st.write("Creates a record in `orders`, adds line item to `order_items`, and deducts product stock automatically.")

    try:
        conn = get_conn()
        custs_df = pd.read_sql("SELECT customer_id, full_name, address FROM customers ORDER BY full_name;", conn)
        prods_df = pd.read_sql("SELECT product_id, product_name, price, stock_quantity FROM products WHERE stock_quantity > 0 ORDER BY product_name;", conn)
        conn.close()

        if custs_df.empty or prods_df.empty:
            st.warning("Make sure you have at least one customer and one in-stock product first.")
        else:
            cust_map = {f"{r['full_name']} (ID: {r['customer_id']})": (r['customer_id'], r['address']) for _, r in custs_df.iterrows()}
            prod_map = {f"{r['product_name']} — PKR {r['price']:,.0f} (Stock: {r['stock_quantity']})": (r['product_id'], float(r['price']), int(r['stock_quantity'])) for _, r in prods_df.iterrows()}

            with st.form("order_form", clear_on_submit=True):
                selected_cust = st.selectbox("Select Customer *", list(cust_map.keys()))
                selected_prod = st.selectbox("Select Product *", list(prod_map.keys()))
                col1, col2 = st.columns(2)
                with col1:
                    qty = st.number_input("Quantity *", min_value=1, step=1, value=1)
                with col2:
                    status = st.selectbox("Order Status", ["Pending", "Processing", "Shipped", "Delivered"])
                shipping_addr = st.text_input("Shipping Address (leave blank to use customer's saved address)")

                if st.form_submit_button("Place Order", use_container_width=True):
                    cust_id, default_addr = cust_map[selected_cust]
                    prod_id, unit_price, available_stock = prod_map[selected_prod]

                    if qty > available_stock:
                        st.error(f"Not enough stock! Only {available_stock} available.")
                    else:
                        total = unit_price * qty
                        final_addr = shipping_addr.strip() or default_addr
                        try:
                            conn = get_conn()
                            cur = conn.cursor()
                            # 1. Insert into orders
                            cur.execute("""
                                INSERT INTO orders (customer_id, status, total_amount, shipping_address)
                                VALUES (%s, %s, %s, %s) RETURNING order_id;
                            """, (cust_id, status, total, final_addr))
                            order_id = cur.fetchone()[0]
                            # 2. Insert into order_items
                            cur.execute("""
                                INSERT INTO order_items (order_id, product_id, quantity, unit_price)
                                VALUES (%s, %s, %s, %s);
                            """, (order_id, prod_id, qty, unit_price))
                            # 3. Deduct stock from products
                            cur.execute("""
                                UPDATE products SET stock_quantity = stock_quantity - %s WHERE product_id = %s;
                            """, (qty, prod_id))
                            conn.commit()
                            cur.close()
                            conn.close()
                            st.success(f"Order #{order_id} placed! Total: **PKR {total:,.0f}**. Stock updated.")
                        except Exception as e:
                            st.error(f"Database error: {e}")
    except Exception as e:
        st.error(f"Error loading data: {e}")

# --- PAGE 3: ADD PRODUCT ---
elif page == "➕ Add Product":
    st.title("➕ Add New Product")
    try:
        conn = get_conn()
        cats_df = pd.read_sql("SELECT category_id, category_name FROM categories ORDER BY category_name;", conn)
        conn.close()
        cat_map = dict(zip(cats_df["category_name"], cats_df["category_id"]))
    except Exception as e:
        st.error(f"Could not load categories: {e}")
        cat_map = {}

    with st.form("product_form", clear_on_submit=True):
        col1, col2 = st.columns(2)
        with col1:
            product_name = st.text_input("Product Name *")
            price = st.number_input("Price (PKR) *", min_value=0.0, step=100.0)
            sku = st.text_input("SKU (e.g., TEE-004)")
        with col2:
            category_name = st.selectbox("Category", list(cat_map.keys()) if cat_map else ["None"])
            stock_qty = st.number_input("Stock Quantity *", min_value=0, step=1)
        description = st.text_area("Description")

        if st.form_submit_button("Save Product", use_container_width=True):
            if not product_name:
                st.warning("Product Name is required.")
            else:
                try:
                    conn = get_conn()
                    cur = conn.cursor()
                    cat_id = cat_map.get(category_name)
                    cur.execute("""
                        INSERT INTO products (product_name, category_id, price, stock_quantity, sku, description)
                        VALUES (%s, %s, %s, %s, %s, %s)
                    """, (product_name, cat_id, price, stock_qty, sku or None, description))
                    conn.commit()
                    cur.close()
                    conn.close()
                    st.success(f"Product **{product_name}** saved!")
                except Exception as e:
                    st.error(f"Database error: {e}")

# --- PAGE 4: ADD CUSTOMER ---
elif page == "👤 Add Customer":
    st.title("👤 Add New Customer")
    with st.form("customer_form", clear_on_submit=True):
        col1, col2 = st.columns(2)
        with col1:
            full_name = st.text_input("Full Name *")
            email = st.text_input("Email *")
        with col2:
            phone = st.text_input("Phone")
            city = st.text_input("City")
        address = st.text_area("Address")

        if st.form_submit_button("Save Customer", use_container_width=True):
            if not full_name or not email:
                st.warning("Full Name and Email are required.")
            else:
                try:
                    conn = get_conn()
                    cur = conn.cursor()
                    cur.execute("""
                        INSERT INTO customers (full_name, email, phone, city, address)
                        VALUES (%s, %s, %s, %s, %s)
                    """, (full_name, email, phone, city, address))
                    conn.commit()
                    cur.close()
                    conn.close()
                    st.success(f"Customer **{full_name}** added!")
                except Exception as e:
                    st.error(f"Database error: {e}")

# --- PAGE 5: ADD CATEGORY ---
elif page == "📂 Add Category":
    st.title("📂 Add New Category")
    with st.form("category_form", clear_on_submit=True):
        category_name = st.text_input("Category Name *")
        cat_desc = st.text_area("Description")

        if st.form_submit_button("Save Category", use_container_width=True):
            if not category_name:
                st.warning("Category Name is required.")
            else:
                try:
                    conn = get_conn()
                    cur = conn.cursor()
                    cur.execute("""
                        INSERT INTO categories (category_name, description)
                        VALUES (%s, %s)
                    """, (category_name, cat_desc))
                    conn.commit()
                    cur.close()
                    conn.close()
                    st.success(f"Category **{category_name}** added!")
                except Exception as e:
                    st.error(f"Database error: {e}")

# --- PAGE 6: VIEW ALL TABLES ---
elif page == "🗄️ View All Tables":
    st.title("🗄️ View Database Tables")
    table_choice = st.selectbox("Select Table", ["products", "customers", "categories", "orders", "order_items"])
    if st.button("Load Table", use_container_width=False):
        try:
            conn = get_conn()
            df = pd.read_sql(f"SELECT * FROM {table_choice};", conn)
            conn.close()
            st.dataframe(df, use_container_width=True)
        except Exception as e:
            st.error(f"Error loading table: {e}")
