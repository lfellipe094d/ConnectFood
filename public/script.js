const menuButton = document.querySelector('.menu-toggle');
const nav = document.querySelector('.nav-links');

menuButton?.addEventListener('click', () => {
  const opened = nav.classList.toggle('open');
  menuButton.setAttribute('aria-expanded', String(opened));
});

nav?.querySelectorAll('a').forEach(link => {
  link.addEventListener('click', () => {
    nav.classList.remove('open');
    menuButton?.setAttribute('aria-expanded', 'false');
  });
});

document.getElementById('year').textContent = new Date().getFullYear();

const config = window.CONNECTFOOD_CONFIG || {};
const whatsappNumber = String(config.whatsappNumber || '').replace(/\D/g, '');
const whatsappMessage = encodeURIComponent(
  config.whatsappMessage || 'Olá! Gostaria de conhecer a ConnectFood.'
);

document.querySelectorAll('.whatsapp-link').forEach(link => {
  if (whatsappNumber) {
    link.href = `https://wa.me/${whatsappNumber}?text=${whatsappMessage}`;
  } else {
    link.href = 'mailto:?subject=Solicita%C3%A7%C3%A3o%20de%20demonstra%C3%A7%C3%A3o%20ConnectFood&body=Ol%C3%A1!%20Gostaria%20de%20conhecer%20a%20ConnectFood.';
    link.removeAttribute('target');
  }
});
