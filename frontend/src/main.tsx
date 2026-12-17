import React from 'react';
import { createRoot } from 'react-dom/client';
import { Amplify } from 'aws-amplify';
import { Authenticator } from '@aws-amplify/ui-react';
import '@aws-amplify/ui-react/styles.css';
import './style.css';
import App from './App';

const config = (window as any).__APP_CONFIG__ || {};
if (config.region && config.userPoolId && config.userPoolClientId) {
  Amplify.configure({ Auth: { Cognito: { userPoolId: config.userPoolId, userPoolClientId: config.userPoolClientId, signUpVerificationMethod: 'code', loginWith: { email: true } } } });
}
createRoot(document.getElementById('root')!).render(config.apiUrl ? <Authenticator>{({ signOut, user }) => <App apiUrl={config.apiUrl} signOut={signOut} user={user} />}</Authenticator> : <App demo />);
