// Trang chủ có logic giỏ hàng riêng; các trang khung liên kết đến trang giỏ hàng.
if (!document.querySelector('#grid')) {
  document.querySelector('#cartOpen')?.addEventListener('click', () => { window.location.href = '/cart'; });
}
